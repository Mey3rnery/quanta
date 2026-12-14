#!/usr/bin/env python3
"""Builds the desktop app for this system: the window, Python, Quanta and its libraries, in one file for the person to open.

    uv run python desktop/build.py            everything: server, window and the .AppImage (into desktop/dist);
                                               on Windows, the installer (.exe; needs node)
    uv run python desktop/build.py --deb      also the .deb and .rpm (needs node; made by the Tauri tools)
    uv run python desktop/build.py --server   only the server folder

The .AppImage uses the WebKitGTK of the person's system (it goes with their graphics driver) and says what to install when it
is missing. Built here it only opens on systems as new as this one: the ones for everybody are made by .github/workflows/desktop.yml."""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HERE = ROOT / "desktop"
WORK, DIST = HERE / "work", HERE / "dist"
SERVER = WORK / "server"
PYTHON = "3.13"
WINDOWS = os.name == "nt"
# the piece that opens an AppImage (MIT), always this one
RUNTIME = "https://github.com/AppImage/type2-runtime/releases/download/20251108/runtime-x86_64"
RUNTIME_SHA = "2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d"
# what nobody runs from inside the app
NOT_NEEDED = ["include", "share", "lib/python*/test", "lib/python*/idlelib", "lib/python*/tkinter", "lib/python*/turtledemo", "lib/python*/ensurepip",
              "lib/python*/lib2to3", "lib/python*/config-*", "lib/tcl*", "lib/tk*", "lib/itcl*", "lib/thread*", "lib/libtcl*", "lib/libtk*", "lib/pkgconfig",
              "lib/python*/lib-dynload/_tkinter*", "lib/python*/site-packages/pip", "lib/python*/site-packages/pip-*",
              "lib/python*/site-packages/*/tests", "lib/python*/site-packages/astropy/*/tests", "lib/python*/site-packages/astropy/*/*/tests",
              # compressions of HDF5 for simulations, 120 MB; the ones detectors use stay (LZ4, bitshuffle, Blosc, Zstd)
              *(f"lib/python*/site-packages/hdf5plugin/plugins/libh5{n}.*" for n in ("sz3", "sz", "sperr"))]


if WINDOWS:  # the same things, where Python keeps them there
    NOT_NEEDED = [p.replace("lib/python*/", "Lib/") for p in NOT_NEEDED if p.startswith("lib/python*/")] + [
        "include", "libs", "tcl", "Scripts", "DLLs/_tkinter*", "DLLs/tcl*", "DLLs/tk*", "Lib/site-packages/hdf5plugin/plugins/*sz3*", "Lib/site-packages/hdf5plugin/plugins/*sperr*"]


def run(*cmd, **kw):
    print("»", *map(str, cmd), flush=True)
    return subprocess.run([str(c) for c in cmd], check=True, **kw)


def size(p: Path) -> str:
    n = p.stat().st_size if p.is_file() else sum(f.stat().st_size for f in p.rglob("*") if f.is_file() and not f.is_symlink())
    return f"{n / 1e6:.0f} MB"


def server():
    """A Python of its own (python-build-standalone, the one uv uses), moved anywhere, with Quanta inside."""
    shutil.rmtree(SERVER, ignore_errors=True)
    WORK.mkdir(parents=True, exist_ok=True)
    run("npm", "run", "build", cwd=ROOT / "frontend", shell=WINDOWS)
    pythons = WORK / "python"
    run("uv", "python", "install", PYTHON, "--install-dir", pythons, "--no-bin")
    found = sorted(p for p in pythons.glob(f"cpython-{PYTHON}.*") if not p.is_symlink())
    shutil.copytree(found[-1], SERVER, symlinks=True)
    python = SERVER / ("python.exe" if WINDOWS else "bin/python3")
    needs = WORK / "requirements.txt"
    run("uv", "export", "--frozen", "--no-dev", "--no-emit-project", "--no-annotate", "-q", "-o", needs, cwd=ROOT)
    pip = ["uv", "pip", "install", "--python", python, "--break-system-packages", "--link-mode", "copy"]
    run(*pip, "--require-hashes", "-r", needs)
    wheels = WORK / "wheel"
    shutil.rmtree(wheels, ignore_errors=True)
    run("uv", "build", "--wheel", "-o", wheels, cwd=ROOT)
    run(*pip, "--no-deps", next(wheels.glob("*.whl")))
    print("antes de enxugar:", size(SERVER))
    for pattern in NOT_NEEDED:
        for p in SERVER.glob(pattern):
            shutil.rmtree(p) if p.is_dir() and not p.is_symlink() else p.unlink()
    for p in (SERVER / "bin").glob("*"):  # scripts with the address of this computer
        if not p.name.startswith("python"):
            p.unlink()
    for p in list(SERVER.rglob("EXTERNALLY-MANAGED")):
        p.unlink()
    # ready to run from a place that can't be written; "unchecked": the dates change when it is packed
    run(python, "-I", "-m", "compileall", "-q", "-j", "0", "--invalidation-mode", "unchecked-hash", SERVER / ("Lib" if WINDOWS else "lib"), stdout=subprocess.DEVNULL)
    run(python, "-I", "-c", "import quanta.app, pathlib; from quanta.app import DIST; assert (DIST / 'index.html').exists(), 'sem as telas'")
    print("servidor:", size(SERVER))


def window():
    run("cargo", "build", "--release", "--locked", cwd=HERE / "src-tauri")


def fetch(url: str, to: Path):
    if not to.exists():
        print("»", url)
        with urllib.request.urlopen(url, timeout=120) as r:
            to.write_bytes(r.read())
    if hashlib.sha256(to.read_bytes()).hexdigest() != RUNTIME_SHA:
        to.unlink()
        sys.exit("o arquivo baixado não é o esperado")


def appimage(version: str) -> Path:
    app = WORK / "Quanta.AppDir"
    shutil.rmtree(app, ignore_errors=True)
    (app / "usr/bin").mkdir(parents=True)
    shutil.copy2(HERE / "src-tauri/target/release/quanta-desktop", app / "usr/bin")
    shutil.copytree(SERVER, app / "usr/lib/Quanta/server", symlinks=True)
    shutil.copy2(HERE / "src-tauri/icons/icon.png", app / "quanta-desktop.png")
    (app / ".DirIcon").symlink_to("quanta-desktop.png")
    (app / "quanta-desktop.desktop").write_text("[Desktop Entry]\nType=Application\nName=Quanta\nExec=quanta-desktop\nIcon=quanta-desktop\nCategories=Science;Education;\n")
    shutil.copy2(HERE / "AppRun", app / "AppRun")
    (app / "AppRun").chmod(0o755)
    runtime, squash = WORK / "runtime-x86_64", WORK / "app.squashfs"
    fetch(RUNTIME, runtime)
    squash.unlink(missing_ok=True)
    run("mksquashfs", app, squash, "-root-owned", "-noappend", "-comp", "zstd", "-Xcompression-level", "19", "-b", "512K", "-quiet", "-no-progress")
    DIST.mkdir(exist_ok=True)
    out = DIST / f"Quanta-{version}-x86_64.AppImage"
    # the app may be open: the new file only takes its place when it is whole
    new = out.with_suffix(".new")
    with new.open("wb") as f:
        for part in (runtime, squash):
            with part.open("rb") as g:
                shutil.copyfileobj(g, f)
    new.chmod(0o755)
    new.replace(out)
    return out


def packages():
    """.deb and .rpm, which ask the system for WebKitGTK by themselves."""
    conf = {"bundle": {"active": True, "targets": ["deb", "rpm"], "resources": {str(SERVER): "server"}, "category": "Education",
                       "shortDescription": "Caderno e gestor de laboratório", "license": "AGPL-3.0-only",
                       "linux": {"deb": {"depends": ["gstreamer1.0-plugins-good", "ocl-icd-libopencl1 | libopencl1"]}, "rpm": {"depends": ["gstreamer1-plugins-good", "libOpenCL.so.1()(64bit)"]}}}}  # sound: see engine.rs; OpenCL: RASPA3
    (WORK / "bundle.json").write_text(json.dumps(conf))
    run("npx", "--yes", "@tauri-apps/cli@2", "build", "--config", WORK / "bundle.json", cwd=HERE / "src-tauri")
    for p in (HERE / "src-tauri/target/release/bundle").glob("*/*.[dr][ep][bm]"):
        shutil.copy2(p, DIST)


def windows_installer():
    """Asks nothing but the language, installs for this person only (no administrator) and brings WebView2 when it is missing."""
    conf = {"bundle": {"active": True, "targets": ["nsis"], "resources": {str(SERVER): "server"}, "icon": ["icons/icon.ico"], "category": "Education",
                       "publisher": "Quanta", "shortDescription": "Caderno e gestor de laboratório", "license": "AGPL-3.0-only",
                       "windows": {"webviewInstallMode": {"type": "downloadBootstrapper", "silent": True},
                                   "nsis": {"installMode": "currentUser", "languages": ["PortugueseBR", "English"], "installerIcon": "icons/icon.ico"}}}}
    (WORK / "bundle.json").write_text(json.dumps(conf), encoding="utf-8")
    run("npx", "--yes", "@tauri-apps/cli@2", "build", "--config", WORK / "bundle.json", cwd=HERE / "src-tauri", shell=True)
    DIST.mkdir(exist_ok=True)
    for p in (HERE / "src-tauri/target/release/bundle/nsis").glob("*.exe"):
        shutil.copy2(p, DIST / p.name.replace("_", "-"))


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--server", action="store_true", help="only the server folder")
    a.add_argument("--keep-server", action="store_true", help="use the server folder already made")
    a.add_argument("--deb", action="store_true", help="also .deb and .rpm")
    o = a.parse_args()
    if not (o.keep_server and SERVER.exists()):
        server()
    if o.server:
        return
    if WINDOWS:
        windows_installer()
        print("\npronto:", *(f"\n  {p}  ({size(p)})" for p in sorted(DIST.iterdir())))
        return
    if not sys.platform.startswith("linux"):
        sys.exit("por enquanto só há instalador para Linux e Windows")
    window()
    version = json.loads((HERE / "src-tauri/tauri.conf.json").read_text())["version"]
    out = appimage(version)
    if o.deb:
        packages()
    print("\npronto:", *(f"\n  {p}  ({size(p)})" for p in sorted(DIST.iterdir())))
    return out


if __name__ == "__main__":
    main()
