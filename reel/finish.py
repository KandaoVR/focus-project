"""The finish every film shares: a little lens and film, the title, the encoder."""
from pathlib import Path
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from focus.synth import FPS

here = Path(__file__).resolve().parent / "renders"      # finished films. Everything else is in work/
work = here / "work"


def font(size, weight):
    f = ImageFont.truetype("/System/Library/Fonts/SFNS.ttf", size)
    f.set_variation_by_name(weight)
    return f


title, link, spoken = font(112, "Semibold"), font(40, "Regular"), font(54, "Medium")
rng = np.random.default_rng(3)
y, x = np.mgrid[-1:1:1920j, -1:1:1080j]
VIGNETTE = (1 - .20 * np.clip((x*x*.5 + y*y*.8), 0, 1.3) ** 1.5)[..., None].astype(np.float32)
SHADE = np.clip((760 - np.arange(1920)) / 460, 0, 1)[:, None, None].astype(np.float32)


def ease(n, a, b, k=8):
    v = float(np.clip(min((n - a + 1) / k, (b - n) / k), 0, 1))
    return v * v * (3 - 2*v)


def film(picture, shade):
    """What a lens and a sensor add: bright things bleed, corners fall off, and nothing is ever perfectly clean."""
    a = np.asarray(picture, np.float32) / 255
    bright = Image.fromarray(np.uint8(255 * np.clip((a.max(2, keepdims=True) - .55) * 2, 0, 1) * a)).resize((270, 480), Image.BILINEAR)
    glow = sum(np.asarray(bright.filter(ImageFilter.GaussianBlur(r)).resize((1080, 1920), Image.BICUBIC), np.float32) * w / 255 for r, w in ((4, .10), (20, .10)))
    a = (1 - (1 - a) * (1 - glow)) * VIGNETTE * (1 - shade * .6 * SHADE)
    noise = Image.fromarray(np.uint8(np.clip(128 + 40*rng.normal(size=(1920, 1080)), 0, 255))).filter(ImageFilter.GaussianBlur(.6))
    noise = (np.asarray(noise, np.float32)[..., None] - 128) / 40 * .022
    a += noise * (.35 + np.sqrt(np.clip(a, 0, 1)) * (1 - a) * 1.6)
    return Image.fromarray(np.uint8(np.clip(a, 0, 1) * 255 + .5))


def finish(path, n, title_at, says=None, shade=1.):
    """One finished frame. says is a spoken line, for people who watch without sound."""
    picture = film(Image.open(path).convert("RGB").resize((1080, 1920), Image.LANCZOS), shade * ease(n, title_at - 6, 9999, 20))
    layer = Image.new("RGBA", picture.size, (255, 255, 255, 0))
    d = ImageDraw.Draw(layer)
    for text, face, at, a in (("Project Focus", title, 330, title_at), ("github.com/initialneil/focus-project", link, 440, title_at + 12)):
        if (v := ease(n, a, 9999, 14)) > 0:
            d.text((540, at), text, font=face, anchor="mm", fill=(255, 255, 255, int(240 * v)))
    if says:
        d.multiline_text((540, 1500), says, font=spoken, anchor="mm", align="center", spacing=14, fill=(255, 255, 255, 235))
    return Image.alpha_composite(picture.convert("RGBA"), layer).convert("RGB")


def encode(pictures, sound, out):
    ffmpeg = subprocess.Popen(f"ffmpeg -loglevel error -y -f rawvideo -pix_fmt rgb24 -s 1080x1920 -r {FPS} -i - -i".split() + [
        str(sound), "-shortest", *"-vf scale=out_color_matrix=bt709 -af loudnorm=I=-16:TP=-1.5:LRA=11 -c:v libx264 -preset slow -crf 16 -pix_fmt yuv420p "
        "-colorspace bt709 -color_primaries bt709 -color_trc bt709 -c:a aac -b:a 192k -ar 48000 -movflags +faststart".split(), str(out)], stdin=subprocess.PIPE)
    for picture in pictures:
        ffmpeg.stdin.write(picture.tobytes())
    ffmpeg.stdin.close()
    if ffmpeg.wait():
        raise SystemExit("ffmpeg failed")
    print(out)
