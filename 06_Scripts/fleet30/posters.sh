set -e
ff=$(echo "$PWD"/02_Tools/vdpk/imageio_ffmpeg/binaries/ffmpeg-linux*)
cd 08_Exports/Fleet30
for n in $(seq -w 01 30);do
 while [[ ! -f $n/verified.json ]]; do sleep 10;done
 "$ff" -v error -y -i "$n/rgb.mp4" -frames:v 1 -q:v 2 -vf scale=720:405 "$n/rgb0.jpg"
 "$ff" -v error -y -i "$n/lidar.mp4" -frames:v 1 -vf scale=720:405 "$n/lidar0.png"
done
