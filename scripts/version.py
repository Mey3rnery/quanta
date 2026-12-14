"""Changes the version everywhere: uv run python scripts/version.py 1.0.0"""

import re
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
new = sys.argv[1]
if not re.fullmatch(r"\d+\.\d{1,3}\.\d{1,3}", new):
    raise SystemExit("use três números, como 1.0.0")
for name, pattern in {"src/quanta/__init__.py": r'(__version__ = ")[^"]+', "pyproject.toml": r'(?m)(^version = ")[^"]+', "desktop/src-tauri/Cargo.toml": r'(?m)(^version = ")[^"]+', "desktop/src-tauri/tauri.conf.json": r'("version": ")[^"]+',
                      "CITATION.cff": r'(?m)(^version: ")[^"]+'}.items():
    f = ROOT / name
    text, n = re.subn(pattern, rf"\g<1>{new}", f.read_text(), count=1)
    assert n == 1, name
    f.write_text(text)
cite = ROOT / "CITATION.cff"
cite.write_text(re.sub(r'(date-released: ")[^"]+', rf"\g<1>{date.today()}", cite.read_text()))
subprocess.run(["uv", "lock", "-q"], cwd=ROOT, check=True)
subprocess.run(["cargo", "update", "-q", "-p", "quanta-desktop", "--offline"], cwd=ROOT / "desktop/src-tauri", check=True)
print("versão", new)
