"""python -m tests   Every test class in its own process, four at a time."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
import subprocess
import sys


def run(name):
    result = subprocess.run([sys.executable, "-m", "unittest", name], text=True, capture_output=True, timeout=240)
    return name, result.returncode, result.stderr


names = [f"tests.{p.stem}.{c}" for p in sorted(Path(__file__).parent.glob("test_*.py"))
         for c in re.findall(r"^class ([A-Z]\w+)\(", p.read_text(), re.M)]
failed = 0
with ThreadPoolExecutor(4) as pool:
    for name, code, text in pool.map(run, names):
        summary = re.search(r"Ran .*", text)
        print("FAIL" if code else "ok  ", name, summary[0] if summary else "", flush=True)
        if code:
            failed += 1
            print(text)
sys.exit(bool(failed))
