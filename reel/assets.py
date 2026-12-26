"""Fetch the CC0 scans the advert uses from Poly Haven into renders/work/assets.   python3 assets.py"""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import urllib.request

HERE = Path(__file__).resolve().parent / "renders/work/assets"
MODELS = dict(book_encyclopedia_set_01="2k", potted_plant_04="2k", stationery_supplies="2k", rubber_duck_toy="2k")
TEXTURES = dict(oak_veneer_01="4k", beige_wall_001="4k", black_walnut_veneer_01="4k")
HDRIS = dict(studio_small_09="4k", photo_studio_loft_hall="2k")


def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "film-asset-fetch/1.0"}), timeout=60).read()


def save(job):
    path, info = job
    if not path.exists() or hashlib.md5(path.read_bytes()).hexdigest() != info["md5"]:
        data = get(info["url"])
        if hashlib.md5(data).hexdigest() != info["md5"]:
            raise ValueError(f"Bad checksum for {path.name}")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return path


def jobs(name, size, kind):
    try:
        files = json.loads(get(f"https://api.polyhaven.com/files/{name}"))
    except urllib.error.HTTPError as error:
        print(f"no {name} ({error.code})")
        return
    if kind == "hdri":
        yield HERE / f"{name}.exr", files["hdri"][size]["exr"]
        return
    blend = files["blend"][size]["blend"]
    yield HERE / name / f"{name}.blend", blend
    for path, info in blend["include"].items():
        target = (HERE / name / path).resolve()
        if HERE.resolve() not in target.parents:
            raise ValueError(f"Unexpected path {path}")
        yield target, info


wanted = [j for kind, group in (("model", MODELS), ("texture", TEXTURES), ("hdri", HDRIS))
          for name, size in group.items() for j in jobs(name, size, kind)]
with ThreadPoolExecutor(6) as pool:
    done = list(pool.map(save, wanted))
print(len(done), "files,", sum(p.stat().st_size for p in done) // 2**20, "MB")
