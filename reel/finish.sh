#!/bin/sh
# finish.sh TAKE.mov START [END]     your filmed take, then the crash zoom and title of renders/focus-advert.mp4
set -eu
[ $# -ge 2 ] || { echo "finish.sh TAKE.mov START [END], in seconds"; exit 1; }
take=$(cd "$(dirname "$1")" && pwd)/$(basename "$1") start=$2 end=${3:-}
cd "$(dirname "$0")"
advert=renders/focus-advert.mp4 out=renders/focus-live.mp4
[ -f "$advert" ] || { echo "No $advert. See the advert in docs/filming.md"; exit 1; }
# The cut hides in the crash zoom: your last half second pushes in, then the advert takes over inside its own.
cut=$(python3 -c "from adbeats import CRASH; print((CRASH + 2) / 24)")
[ -n "$end" ] || end=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$take")
length=$(echo "$end - $start" | bc -l)
push=$(echo "$length - 0.5" | bc -l)
[ "$(echo "$push > 0" | bc -l)" = 1 ] || { echo "The take must be longer than half a second"; exit 1; }
if [ -z "$(ffprobe -v error -select_streams a -show_entries stream=index -of csv=p=0 "$take")" ]; then
    tone="anullsrc=r=48000:cl=stereo,atrim=0:$length[a0];"
else
    tone="[0:a]aresample=48000,aformat=channel_layouts=stereo,apad,atrim=0:$length,loudnorm=I=-16:TP=-1.5,aresample=48000[a0];"
fi
ffmpeg -loglevel error -y -ss "$start" -t "$length" -i "$take" -i "$advert" -filter_complex "
[0:v]fps=24,scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,
zoompan=z='1+1.6*pow(max(0,(on/24-$push)/0.5),3)':x='(iw-iw/zoom)*${FOCUS_X:-0.35}':y='(ih-ih/zoom)*${FOCUS_Y:-0.5}':d=1:s=1080x1920:fps=24,format=yuv420p[v0];
[1:v]trim=start=$cut,setpts=PTS-STARTPTS,setsar=1,fps=24,format=yuv420p[v1];
$tone
[1:a]atrim=start=$cut,asetpts=PTS-STARTPTS[a1];
[v0][a0][v1][a1]concat=n=2:v=1:a=1[v][a]" -map '[v]' -map '[a]' \
    -c:v libx264 -preset slow -crf 17 -pix_fmt yuv420p -colorspace bt709 -color_primaries bt709 -color_trc bt709 \
    -c:a aac -b:a 192k -ar 48000 -movflags +faststart "$out"
echo "reel/$out"
