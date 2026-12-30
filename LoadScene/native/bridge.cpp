// Synchronous ctypes facade. Only the SDK decodes packets and assembles scans.
#include <condition_variable>
#include <mutex>
#include <memory>
#include "hesai_lidar_sdk.hpp"

namespace {
using Point = LidarPointXYZICRTT;
using Scan = LidarDecodedFrame<Point>;
struct Output {
    float x, y, z, intensity;
    uint16_t ring;
    uint8_t return_type, reserved;
    uint32_t time_offset_us;
};
static_assert(sizeof(Output) == 24);
uint64_t point_ns(const Point& p) {
    return p.timeSecond * 1000000000ULL + p.timeNanosecond;
}
struct Receiver {
    std::mutex mutex;
    std::condition_variable ready;
    const Scan* scan = nullptr;
    bool closing = false;
    bool replay = false;
    HesaiLidarSdk<Point> sdk;

    void receive(const Scan& frame) {
        std::unique_lock<std::mutex> lock(mutex);
        if (closing) return;
        // Hold the SDK frame alive until the consumer has finished converting.
        scan = &frame;
        ready.notify_one();
        ready.wait(lock, [this] { return !scan || closing; });
    }
    ~Receiver() {
        {
            std::lock_guard<std::mutex> lock(mutex);
            closing = true;
            ready.notify_all();
        }
        sdk.Stop();
    }
};
}

extern "C" void* ot_open(const char* path, const char* angles, const char* firetimes,
                        const char* device, const char* host, int udp, int ptc,
                        int src_port, int timeout_ms) noexcept {
    try {
        auto r = std::make_unique<Receiver>();
        DriverParam params{};
        auto& in = params.input_param;
        r->replay = *path;
        in.source_type = r->replay ? DATA_FROM_PCAP : DATA_FROM_LIDAR;
        in.pcap_path = path;
        in.device_ip_address = device;
        in.host_ip_address = host;
        in.udp_port = udp;
        in.device_udp_src_port = src_port;
        in.use_ptc_connected = !r->replay && ptc != 0;
        in.ptc_port = ptc;
        in.correction_file_path = angles;
        in.firetimes_path = firetimes;
        in.recv_point_cloud_timeout = timeout_ms / 1000.f;
        in.ptc_connect_timeout = timeout_ms / 1000.f;
        params.decoder_param.pcap_play_synchronization = false;
        params.log_level = HESAI_LOG_ERROR | HESAI_LOG_FATAL;
        if (!r->sdk.Init(params)) return nullptr;
        r->sdk.RegRecvCallback([ptr=r.get()](const Scan& frame) { ptr->receive(frame); });
        r->sdk.Start();
        if (r->sdk.lidar_ptr_->GetInitFinish(FailInit)) return nullptr;
        return r.release();
    } catch (...) { return nullptr; }
}

// Positive count, 0 timeout, -1 end of PCAP, -2 capacity, -3 SDK/timestamp error.
extern "C" int ot_read(void* handle, Output* out, uint32_t capacity, int return_type,
                       int64_t* ns, int timeout_ms) noexcept {
    auto& r = *static_cast<Receiver*>(handle);
    std::unique_lock<std::mutex> lock(r.mutex);
    auto lidar = r.sdk.lidar_ptr_;
    if (!r.ready.wait_for(lock, std::chrono::milliseconds(timeout_ms),
                          [&] { return r.scan != nullptr; })) {
        if (lidar->GetInitFinish(FailInit)) return -3;
        if (!r.replay || !lidar->IsPlayEnded() || !lidar->origin_packets_buffer_.empty())
            return 0;
        // A final packet can still be in the decoder after the input queue drains.
        if (!r.ready.wait_for(lock, std::chrono::milliseconds(20), [&]{return r.scan != nullptr;}))
            return -1;
    }
    const auto n = r.scan->points_num;
    const auto* points = r.scan->points;
    int result = -2;
    if (n && n <= capacity) {
        auto start = point_ns(points[0]);
        for (uint32_t i = 1; i < n; ++i) start = std::min(start, point_ns(points[i]));
        *ns = start;
        result = start ? static_cast<int>(n) : -3;
        for (uint32_t i = 0; i < n; ++i) {
            const auto& p = points[i];
            auto us = (point_ns(p) - start) / 1000;
            if (us > UINT32_MAX) { result = -3; break; }
            out[i] = {p.x, p.y, p.z, float(p.intensity), p.ring,
                      uint8_t(return_type), 0, uint32_t(us)};
        }
    }
    r.scan = nullptr;
    r.ready.notify_one();
    return result;
}
extern "C" void ot_close(void* handle) { delete static_cast<Receiver*>(handle); }
