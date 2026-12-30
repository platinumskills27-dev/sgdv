set -euo pipefail
ff=$(echo "$PWD"/02_Tools/tour-env/lib/python*/site-packages/imageio_ffmpeg/binaries/ffmpeg-linux*)
cd /dev/shm/ZHEC_Shift6_20261228
font=/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc
"$ff" -v error -nostdin -y -threads 3 -i old-rgb.mp4 -threads 3 -i rgb.mp4 -threads 2 -i old-lidar.mp4 -threads 2 -i lidar.mp4 -filter_complex_threads 4 -filter_complex "
[0:v]scale=960:704:flags=lanczos,setsar=1[a];
[1:v]split[new][src];[new]scale=960:704:flags=lanczos,setsar=1[b];
[src]scale=-2:720:flags=lanczos,setsar=1,pad=1280:720:(ow-iw)/2:0:black[small];
[2:v]scale=960:540,setsar=1[c];[3:v]scale=960:540,setsar=1[d];
[a][b]hstack[ab];[c][d]hstack[cd];[ab][cd]vstack,pad=1920:1320:0:76:color=0x102935,drawbox=x=958:y=0:w=4:h=1320:color=0x102935:t=fill,drawtext=fontfile=$font:text='原位置   /   雷达到首条停位线 9.74 m':fontcolor=white:fontsize=30:x=36:y=21,drawtext=fontfile=$font:text='后移 6 m   /   雷达到首条停位线 15.74 m':fontcolor=0x74e5d6:fontsize=30:x=996:y=21[comp]" -map '[comp]' -an -c:v libx264 -threads 6 -crf 16 -preset veryfast -pix_fmt yuv420p -movflags +faststart compare.mp4 -map '[small]' -an -c:v libx264 -threads 3 -crf 17 -preset veryfast -pix_fmt yuv420p -movflags +faststart rgb_720p.mp4
for f in compare rgb_720p; do "$ff" -v error -xerror -i "$f.mp4" -progress pipe:1 -f null - | tail -12; done
"$ff" -v error -y -ss 89 -i compare.mp4 -frames:v 1 -vf scale=1152:792 compare.png
