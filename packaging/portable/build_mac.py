"""Cross-build VERBATIM.app + DMG for Apple Silicon on Linux (3.8 recipe; replaces build_mac_dmg_on_linux.sh).

  python packaging/portable/build_mac.py <workdir> <models_cache> <hfsplus> <dmg>

1. python-build-standalone 3.12 (aarch64-apple-darwin)
2. macOS 14+ arm64 wheels via pip --platform macosx_14_0_arm64 (so nothing needs a newer macOS)
3. Qt for Python 6.9.3 (6.12 needs macOS 26); Qt Multimedia + FFmpeg from the Addons wheel; unused Qt removed
4. universal binaries thinned to arm64 (each slice keeps its signature); bytecode compiled with the same Python
5. bundled models (Parakeet, studio voices, UVR) + llama.cpp; HFS+ image → compressed UDIF DMG
"""
import os
import shutil
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))
import macho  # noqa: E402

from verbatim import __version__ as VER  # noqa: E402

PBS = ("https://github.com/astral-sh/python-build-standalone/releases/download/20261013/"
       "cpython-3.12.15+20261013-{arch}-install_only.tar.gz")
TAGS = ["--platform", "macosx_14_0_arm64", "--python-version", "3.12", "--implementation", "cp",
        "--abi", "cp312", "--abi", "abi3", "--abi", "none", "--only-binary=:all:"]
REQS = ["numpy>=1.26,<2.4", "onnxruntime>=1.18,<2", "sherpa-onnx>=1.12,<2", "openpyxl>=3.1,<4", "python-docx>=1.1,<2",
        "rapidfuzz>=3.6,<4", "requests>=2.31,<3", "keyring>=25,<26", "imageio-ffmpeg>=0.5,<1", "cryptography>=42,<47",
        "PySide6-Essentials==6.9.3", "shiboken6==6.9.3", "mlx>=0.25", "numba", "tqdm", "more-itertools", "tiktoken",
        "huggingface_hub", "scipy", "ctranslate2>=4.4,<5", "sentencepiece>=0.2,<1", "pyyaml", "tokenizers>=0.20,<1",
        "opencv-python-headless>=4.9,<5", "soundfile", "sounddevice",
        # 3.9 live calls: the Mac's own sound through ScreenCaptureKit
        "pyobjc-core", "pyobjc-framework-ScreenCaptureKit", "pyobjc-framework-CoreMedia",
        "pyobjc-framework-libdispatch",
        # 3.10 admin team-learning sign-in (Microsoft device code)
        "msal>=1.30,<2", "PyJWT>=2,<3"]
KEEP_QT = {"QtCore", "QtGui", "QtWidgets", "QtDBus", "QtSvg", "QtNetwork", "QtMultimedia", "QtMultimediaWidgets",
           "QtConcurrent", "QtOpenGL", "QtOpenGLWidgets"}


def run(cmd, **kw):
    print("+", " ".join(str(c) for c in cmd)[:220], flush=True)
    subprocess.run([str(c) for c in cmd], check=True, **kw)


def fetch_tar(url, dest: Path):
    dest.mkdir(parents=True, exist_ok=True)
    tgz = dest.parent / (dest.name + ".tgz")
    if not tgz.exists():
        urllib.request.urlretrieve(url, tgz)
    with tarfile.open(tgz) as t:
        t.extractall(dest, filter="tar")


def pip_target(target: Path, args):
    run([sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check", "--target", str(target), *TAGS,
         *args])


def main(w: Path, cache: Path, hfsplus: str, dmgtool: str):
    w.mkdir(parents=True, exist_ok=True)
    app = w / "VERBATIM.app"
    R = app / "Contents" / "Resources"
    sp = R / "site-packages"
    if app.exists():
        shutil.rmtree(app)
    (app / "Contents" / "MacOS").mkdir(parents=True)
    R.mkdir(parents=True)
    # 1 Python
    if not (w / "pbs-mac").exists():
        fetch_tar(PBS.format(arch="aarch64-apple-darwin"), w / "pbs-mac")
    shutil.copytree(w / "pbs-mac" / "python", R / "python", symlinks=True)
    # 2 wheels
    if not (w / "sp-cache").exists():
        pip_target(w / "sp-cache", REQS)
        pip_target(w / "sp-cache-nodeps", ["--no-deps", "mlx-whisper", "PySide6-Addons==6.9.3"])
    shutil.copytree(w / "sp-cache", sp, symlinks=True)
    add = w / "sp-cache-nodeps"
    for d in add.iterdir():
        if d.name.startswith("mlx_whisper"):
            shutil.copytree(d, sp / d.name, dirs_exist_ok=True)
    # 3 Qt: multimedia pieces from Addons, then drop unused frameworks
    qa, qs = add / "PySide6", sp / "PySide6"
    for f in qa.glob("QtMultimedia*"):
        shutil.copy2(f, qs / f.name)
    for fw in ("QtMultimedia", "QtMultimediaWidgets"):
        src = qa / "Qt" / "lib" / f"{fw}.framework"
        if src.exists():
            shutil.copytree(src, qs / "Qt" / "lib" / src.name, symlinks=True, dirs_exist_ok=True)
    for lib in (qa / "Qt" / "lib").glob("lib*.dylib"):        # FFmpeg (libavcodec, libavformat, …)
        shutil.copy2(lib, qs / "Qt" / "lib" / lib.name)
    if (qa / "Qt" / "plugins" / "multimedia").exists():
        shutil.copytree(qa / "Qt" / "plugins" / "multimedia", qs / "Qt" / "plugins" / "multimedia", dirs_exist_ok=True)
    for fw in (qs / "Qt" / "lib").glob("*.framework"):
        if fw.name[:-10] not in KEEP_QT:
            shutil.rmtree(fw)
    for x in ("Assistant.app", "Designer.app", "Linguist.app", "Qt/qml", "include", "typesystems", "glue", "doc",
              "Qt/translations", "Qt/metatypes"):
        shutil.rmtree(qs / x, ignore_errors=True)
    for so in sorted(set(qs.glob("Qt*.so"))):
        mod = so.name.split(".")[0]
        if mod not in KEEP_QT:
            so.unlink(missing_ok=True)
            for pyi in qs.glob(mod + ".pyi"):
                pyi.unlink(missing_ok=True)
    for x in ("mlx/include", "bin", "cv2/data"):
        shutil.rmtree(sp / x, ignore_errors=True)
    for t in sp.rglob("tests"):
        if t.is_dir() and t.parent.name in ("numpy", "scipy", "pandas", "numba", "sklearn"):
            shutil.rmtree(t, ignore_errors=True)
    # 4 thin
    n = 0
    for f in R.rglob("*"):
        if f.is_file() and not f.is_symlink() and macho.kind(f) == "fat":
            macho.thin(f)
            n += 1
    print("thinned", n, "universal files")
    have = {p.name for p in (qs / "Qt" / "lib").glob("*.framework")}
    for f in list(qs.rglob("*")):   # drop plugins / helper libs that need Qt modules we removed (QML, Quick…)
        if f.is_file() and not f.is_symlink() and macho.kind(f) == "macho" and \
                ".framework" not in str(f) and not (f.name.split(".")[0] in KEEP_QT and f.suffix == ".so"):
            need = {d.split("/")[1] for d in macho.deps(f) if d.startswith("@rpath/Qt") and ".framework" in d}
            if need - have:
                f.unlink()
    missing = set()
    for f in qs.rglob("*"):
        if f.is_file() and not f.is_symlink() and macho.kind(f) == "macho":
            for d in macho.deps(f):
                if d.startswith("@rpath/Qt") and ".framework" in d:
                    fw = d.split("/")[1]
                    if fw not in have:
                        missing.add((f.name, fw))
    if missing:
        raise SystemExit(f"Qt dependency closure broken: {sorted(missing)[:10]}")
    # app + data
    a = R / "app"
    a.mkdir()
    for x in ("verbatim", "assets", "engine_host"):
        shutil.copytree(ROOT / x, a / x, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for x in ("run.py", "LICENSE", "THIRD_PARTY_NOTICES.md"):
        shutil.copy2(ROOT / x, a / x)
    shutil.copytree(cache / "models", a / "models")
    shutil.copytree(cache / "llama.cpp" / "mac", a / "llama.cpp")
    shutil.copy2(ROOT / "assets" / "VERBATIM.icns", R / "VERBATIM.icns")
    # bytecode, compiled by the same CPython (Linux build of the same release)
    if not (w / "pbs-linux").exists():
        fetch_tar(PBS.format(arch="x86_64-unknown-linux-gnu"), w / "pbs-linux")
    lpy = w / "pbs-linux" / "python" / "bin" / "python3.12"
    subprocess.run([str(lpy), "-m", "compileall", "-q", "-j", "8", "-x", r"(tests?/|/test_)", str(sp), str(a)],
                   check=False)
    # launcher + plist
    shutil.copy2(HERE / "mac" / "launcher.sh", app / "Contents" / "MacOS" / "VERBATIM")
    (app / "Contents" / "MacOS" / "VERBATIM").chmod(0o755)
    plist = (HERE / "mac" / "Info.plist").read_text().replace("2.1.0", VER)
    (app / "Contents" / "Info.plist").write_text(plist)
    (app / "Contents" / "PkgInfo").write_text("APPL????")
    # 5 DMG
    stage = w / "stage"
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir()
    shutil.copytree(app, stage / "VERBATIM.app", symlinks=True)
    for f in ("If VERBATIM won't open.command",):
        if (ROOT / "scripts" / "mac" / f).exists():
            shutil.copy2(ROOT / "scripts" / "mac" / f, stage / f)
    size = sum(f.stat().st_size for f in stage.rglob("*") if f.is_file() and not f.is_symlink()) // 1_000_000
    raw = w / "raw.img"
    run([sys.executable, HERE / "mkhfsplus.py", raw, size * 13 // 10 + 200, f"VERBATIM {VER}"])
    flat = w / "flat"
    shutil.rmtree(flat, ignore_errors=True)
    shutil.copytree(stage, flat, symlinks=False, ignore_dangling_symlinks=True)
    for l in [p for p in flat.rglob("*") if p.is_symlink()]:
        l.unlink()
    run([hfsplus, raw, "addall", flat], stdout=subprocess.DEVNULL)
    links = [p for p in stage.rglob("*") if p.is_symlink()]
    for p in stage.rglob("*"):
        if p.is_file() and not p.is_symlink() and os.access(p, os.X_OK):
            subprocess.run([hfsplus, raw, "chmod", "755", "/" + str(p.relative_to(stage))], stdout=subprocess.DEVNULL)
    for l in links:
        subprocess.run([hfsplus, raw, "symlink", "/" + str(l.relative_to(stage)), os.readlink(l)],
                       stdout=subprocess.DEVNULL)
    subprocess.run([hfsplus, raw, "symlink", "/Applications", "/Applications"], stdout=subprocess.DEVNULL)
    out = w / f"VERBATIM-{VER}-mac-arm64.dmg"
    run([dmgtool, raw, out], stdout=subprocess.DEVNULL)
    raw.unlink()
    print("DMG", out, out.stat().st_size // 1_000_000, "MB", "symlinks", len(links))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4])
