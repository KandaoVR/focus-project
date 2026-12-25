#!/bin/sh
# Render alternate frames, reusing the still opening and sampling the zoom at 24 fps.
set -eu
cd "$(dirname "$0")"
./run.sh 1 $(seq 21 2 239) $(seq 152 2 166)
for n in $(seq 1 240); do
    src=$n
    if [ "$n" -lt 21 ]; then src=1
    elif [ $((n%2)) -eq 0 ] && { [ "$n" -lt 152 ] || [ "$n" -gt 166 ]; }; then src=$((n-1))
    fi
    printf "file 'frame_%04d.png'\nduration 0.041666667\n" "$src"
done > renders/edit.txt
ffmpeg -loglevel error -y -f concat -safe 0 -i renders/edit.txt -vf 'settb=1/24,setpts=N' -r 24 \
    -c:v libx264 -pix_fmt yuv420p -crf 16 -movflags +faststart renders/project-focus.mp4
