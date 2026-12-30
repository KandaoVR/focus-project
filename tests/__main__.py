"""python -m tests   Every test in its own process, four at a time."""
from concurrent.futures import ThreadPoolExecutor
import re
import subprocess
import sys
import unittest


def run(name):
    result = subprocess.run([sys.executable, "-m", "unittest", name], text=True, capture_output=True, timeout=240)
    return name, result.returncode, result.stderr


def tests(suite):
    for item in suite:
        yield from tests(item) if isinstance(item, unittest.TestSuite) else [item.id()]


names = list(tests(unittest.defaultTestLoader.discover("tests", top_level_dir=".")))
failed = 0
with ThreadPoolExecutor(4) as pool:
    for name, code, text in pool.map(run, names):
        summary = re.search(r"Ran .*", text)
        print("FAIL" if code else "ok  ", name, summary[0] if summary else "", flush=True)
        if code:
            failed += 1
            print(text)
sys.exit(bool(failed))
