// Offline ZHEC_TEST10 OT128 v1.4, fixed 600 rpm and one return only.
// The Python caller has already authenticated the five files against the manifest.
#include <cstdint>
#include <cstring>

namespace {
struct Point {
    float x, y, z, intensity;
    uint16_t ring;
    uint8_t echo, reserved;
    uint32_t offset_us;
};
struct Ray { float x, y, z; uint32_t offset_us; };
static_assert(sizeof(Point) == 24 && sizeof(Ray) == 16);
uint16_t u16(const uint8_t *p) { return p[0] | (p[1] << 8); }
uint32_t u32(const uint8_t *p) { return u16(p) | (uint32_t(u16(p+2)) << 16); }
}

extern "C" int decode_circle(const uint8_t *packets, uint32_t sec, uint32_t circle,
                             const Ray *rays, Point *out) {
    constexpr uint8_t signature[] = {238,255,1,4,0,0,128,2,1,4,2,1};
    int n = 0;
    for (uint32_t k=0; k<900; ++k) {
        auto p = packets + k*880;
        const uint32_t id = circle*900+k;
        const uint32_t second = sec + circle/10;
        const uint32_t us = (circle%10)*100000 + (2*k+1)*100000/1800;
        if (u32(p+8)!=864 || u32(p+12)!=864 || std::memcmp(p+58,signature,12)
            || p[857]!=2 || p[858]!=0x33 || u16(p+859)!=600
            || u32(p+872)!=id || u32(p)!=second || u32(p+4)!=us
            || __builtin_bswap32(u32(p+863))!=second || u32(p+867)!=us)
            return -(int(k)+1);
        for (int b=0; b<2; ++b) {
            auto block = p+70+b*386;
            const int az = 2*k+b;
            if (u16(block)!=az*20) return -(int(k)+1);
            for (uint16_t ring=0; ring<128; ++ring) {
                auto ch = block+2+ring*3;
                if (!u16(ch)) continue;
                const float d = u16(ch)*0.004f;
                const auto &r = rays[az*128+ring];
                out[n++] = {d*r.x,d*r.y,d*r.z,float(ch[2]),ring,0,0,r.offset_us};
            }
        }
    }
    return n;
}
