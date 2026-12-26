#!/bin/sh
# finish.sh                    master frames + sound -> renders/project-focus.mp4
# finish.sh TAKE.mov START [END]  your filmed take, then the Blender punch-in and end card
set -eu
cd "$(dirname "$0")"
uv run --project .. python sound.py renders/work/sound.wav
encode="-c:v libx264 -preset slow -crf 17 -pix_fmt yuv420p -colorspace bt709 -color_primaries bt709 -color_trc bt709 -c:a aac -b:a 192k -ar 48000 -movflags +faststart"
count=$(find renders/work/master -name 'frame_*.png' | wc -l | tr -d ' ')
[ "$count" = 288 ] || { echo "Master has $count of 288 frames. Run: ./run.sh build.py --out renders/work/master 1-288"; exit 1; }
if [ $# -eq 0 ]; then
    ffmpeg -loglevel error -y -framerate 24 -i renders/work/master/frame_%04d.png -i renders/work/sound.wav \
        -shortest -r 24 $encode renders/project-focus.mp4
    echo renders/project-focus.mp4
    exit
fi
# The cut hides in the crash zoom: your last half second pushes in, then CG takes over at frame 151.
take=$1 start=$2 end=${3:-}
[ -n "$end" ] || end=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$take")
length=$(echo "$end - $start" | bc -l)
push=$(echo "$length - 0.5" | bc -l)
[ "$(echo "$push > 0" | bc -l)" = 1 ] || { echo "The take must be longer than half a second"; exit 1; }
tone=
if [ -z "$(ffprobe -v error -select_streams a -show_entries stream=index -of csv=p=0 "$take")" ]; then
    tone="anullsrc=r=48000:cl=stereo,atrim=0:$length[a0];"
else
    tone="[0:a]aresample=48000,aformat=channel_layouts=stereo,apad,atrim=0:$length,loudnorm=I=-20:TP=-2,aresample=48000[a0];"
fi
ffmpeg -loglevel error -y -ss "$start" -t "$length" -i "$take" \
    -framerate 24 -start_number 151 -i renders/work/master/frame_%04d.png -i renders/work/sound.wav -filter_complex "
[0:v]fps=24,scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,
zoompan=z='1+1.6*pow(max(0,(on/24-$push)/0.5),3)':x='(iw-iw/zoom)*${FOCUS_X:-0.35}':y='(ih-ih/zoom)*${FOCUS_Y:-0.5}':d=1:s=1080x1920:fps=24,format=yuv420p[v0];
[1:v]setsar=1,fps=24,format=yuv420p[v1];
$tone
[2:a]atrim=start=6.25,asetpts=PTS-STARTPTS[a1];
[v0][a0][v1][a1]concat=n=2:v=1:a=1[v][a]" -map '[v]' -map '[a]' $encode renders/project-focus-live.mp4
echo renders/project-focus-live.mp4
