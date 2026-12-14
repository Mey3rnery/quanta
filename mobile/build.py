#!/usr/bin/env python3
"""Builds the Android app into mobile/dist/Quanta-<version>.apk, with the Android tools only (no Gradle).

    python mobile/build.py              # arm64: phones and tablets of today
    python mobile/build.py --emulator   # also x86_64, to test on a virtual phone; the name ends in -teste

ANDROID_HOME and JAVA_HOME say where the tools are (~/Android/Sdk and ~/Android/jdk when absent). Needs: platforms;android-36,
build-tools;36.0.0, an ndk and `rustup target add aarch64-linux-android`.
The key that signs the app is ~/Android/quanta-chave.p12, made on the first run. Android only updates an app signed with the SAME
key: losing it means everybody has to uninstall first. It never goes to the repository.
"""
import json
import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent.resolve()
ROOT, WORK, DIST = HERE.parent, HERE / "work", HERE / "dist"
MIN, TARGET = 29, 36
PACKAGE = "io.github.mey3rnery.quanta"
ARCHS = {"aarch64-linux-android": "arm64-v8a", "x86_64-linux-android": "x86_64"}


def run(*cmd, **kw):
    print("»", Path(str(cmd[0])).name, *[str(c) for c in cmd[1:4]], "…", flush=True)
    subprocess.run([str(c) for c in cmd], check=True, **kw)


def main() -> None:
    sdk = Path(os.environ.get("ANDROID_HOME") or Path.home() / "Android/Sdk")
    jdk = Path(os.environ.get("JAVA_HOME") or Path.home() / "Android/jdk")
    tools, platform = sdk / "build-tools/36.0.0", sdk / f"platforms/android-{TARGET}/android.jar"
    ndk = Path(os.environ.get("ANDROID_NDK_HOME") or sorted((sdk / "ndk").iterdir())[-1]) / "toolchains/llvm/prebuilt/linux-x86_64/bin"
    env = {**os.environ, "JAVA_HOME": str(jdk), "PATH": f"{jdk / 'bin'}:{os.environ['PATH']}"}
    test = "--emulator" in sys.argv
    version = json.loads((ROOT / "desktop/src-tauri/tauri.conf.json").read_text())["version"]
    # always growing, or Android refuses the update
    code = str(sum(int(n) * k for n, k in zip(version.split("."), (1_000_000, 1_000, 1))))  # 1.2.3 is 1002003

    shutil.rmtree(WORK, ignore_errors=True)
    (WORK / "gen").mkdir(parents=True)
    DIST.mkdir(exist_ok=True)
    for target, abi in ARCHS.items():
        if target != "aarch64-linux-android" and not test:
            continue
        cc, up = ndk / f"{target}{MIN}-clang", target.replace("-", "_")
        run("cargo", "build", "--release", "--target", target, cwd=HERE, env={
            **env, f"CC_{up}": str(cc), f"AR_{up}": str(ndk / "llvm-ar"), f"CARGO_TARGET_{up.upper()}_LINKER": str(cc)})
        (WORK / "apk/lib" / abi).mkdir(parents=True)
        shutil.copy(HERE / "target" / target / "release/libquanta.so", WORK / "apk/lib" / abi)

    (WORK / "assets").mkdir()
    shutil.copy(ROOT / "desktop/ui/index.html", WORK / "assets")
    shutil.copy(ROOT / "frontend/node_modules/jsqr/dist/jsQR.js", WORK / "assets/jsqr.js")
    run(tools / "aapt2", "compile", "--dir", HERE / "android/res", "-o", WORK / "res.zip")
    run(tools / "aapt2", "link", "-o", WORK / "base.apk", "-I", platform, "--manifest", HERE / "android/AndroidManifest.xml", "-A", WORK / "assets",
        "--java", WORK / "gen", "--min-sdk-version", MIN, "--target-sdk-version", TARGET, "--version-code", code, "--version-name", version, *(["--debug-mode"] if test else []), WORK / "res.zip")
    run(jdk / "bin/javac", "-Xlint:-options", "-nowarn", "--release", "11", "-classpath", platform, "-d", WORK / "classes", *HERE.glob("android/java/**/*.java"), *WORK.glob("gen/**/*.java"))
    run(tools / "d8", "--release", "--min-api", MIN, "--lib", platform, "--output", WORK / "apk", *WORK.glob("classes/**/*.class"), env=env)

    # libraries go in uncompressed and aligned: Android reads them straight from the file
    run("python3", "-c", "import sys,zipfile,pathlib\n"
        "z=zipfile.ZipFile(sys.argv[1],'a'); r=pathlib.Path(sys.argv[2])\n"
        "for f in sorted(p for p in r.rglob('*') if p.is_file()): z.write(f,f.relative_to(r),zipfile.ZIP_STORED if f.suffix=='.so' else zipfile.ZIP_DEFLATED)\n"
        "z.close()", WORK / "base.apk", WORK / "apk")
    run(tools / "zipalign", "-f", "-P", "16", "4", WORK / "base.apk", WORK / "aligned.apk")

    key = Path(os.environ.get("QUANTA_ANDROID_KEY") or Path.home() / "Android/quanta-chave.p12")
    secret = key.with_suffix(".senha")
    if not key.exists():
        secret.touch(mode=0o600)
        secret.write_text(secrets.token_urlsafe(24))
        run(jdk / "bin/keytool", "-genkeypair", "-keystore", key, "-storetype", "PKCS12", "-storepass:file", secret, "-alias", "quanta", "-keyalg", "RSA",
            "-keysize", "4096", "-validity", "20000", "-dname", "CN=Quanta")
        key.chmod(0o600)
        print(f"!! chave nova em {key}: guarde uma cópia dela e de {secret.name}")
    out = DIST / f"Quanta-{version}{'-teste' if test else ''}.apk"
    run(tools / "apksigner", "sign", "--ks", key, "--ks-pass", f"file:{secret}", "--ks-key-alias", "quanta", "--out", out, WORK / "aligned.apk", env=env)
    run(tools / "apksigner", "verify", out, env=env)
    out.with_suffix(".apk.idsig").unlink(missing_ok=True)
    print(f"\npronto: {out}  ({out.stat().st_size / 1e6:.0f} MB)")


if __name__ == "__main__":
    main()
