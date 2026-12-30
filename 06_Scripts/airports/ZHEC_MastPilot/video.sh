set -e
ff=$(echo "$PWD"/02_Tools/vdpk/imageio_ffmpeg/binaries/ffmpeg-linux*)
p=$PWD/06_Scripts/pilot
qa=/dev/shm/ZHEC_MastPilot_20261228/$ID
cd /dev/shm/ZHEC_MastPilot_20261228/work/$ID
if [[ "$1" = laser ]]; then
 "$p/offline" "$ff -nostdin -v error -y -f rawvideo -pix_fmt rgb24 -s 1280x720 -r 10 -i - -c:v libx264 -crf 16 -pix_fmt yuv420p -movflags +faststart lidar.mp4" >"$qa/decode.log"
else
 test $(find "$qa/frames" -name '*.jpg'|wc -l) = 900
 "$ff" -v error -y -framerate 10 -i "$qa/frames/%04d.jpg" -c:v libx264 -crf 16 -pix_fmt yuv420p -movflags +faststart rgb.mp4
fi
