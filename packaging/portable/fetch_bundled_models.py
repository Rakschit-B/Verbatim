"""Download the models that ship inside the installers (all from GitHub releases) into <dest>/models.

Usage: python fetch_bundled_models.py <dest>
Layout matches resource_root()/models: sherpa/<parakeet>, tts/<engine>, separation/UVR…, plus llama.cpp/<platform>.
"""
import sys
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from verbatim import llm, tts  # noqa: E402
from verbatim.download import fetch  # noqa: E402

PARAKEET = ("https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"
            "sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8.tar.bz2")
UVR = "https://github.com/k2-fsa/sherpa-onnx/releases/download/source-separation-models/UVR-MDX-NET-Voc_FT.onnx"


def say(f, m):
    print(f"  {m}", flush=True)


def main(dest: Path):
    m = dest / "models"
    (m / "sherpa").mkdir(parents=True, exist_ok=True)
    if not any((m / "sherpa").glob("*parakeet*")):
        tmp = m / "sherpa" / "p.tar.bz2"
        fetch(PARAKEET, tmp, say, "Parakeet")
        with tarfile.open(tmp) as t:
            t.extractall(m / "sherpa", members=[x for x in t.getmembers() if "test_wavs" not in x.name],
                         filter="data")
        tmp.unlink()
    for eng in ("st", "ko", "zv"):
        tts.ensure(eng, say, root=m / "tts")
    spk = m / "speaker" / "campplus_en_voxceleb_16k.onnx"      # 3.12 voice-similarity checks (Apache-2.0, 28 MB)
    if not spk.exists():
        from verbatim.voicequality import SPK_URL

        fetch(SPK_URL, spk, say, "speaker model")
    sep = m / "separation" / "UVR-MDX-NET-Voc_FT.onnx"
    if not sep.exists():
        fetch(UVR, sep, say, "UVR")
    for suffix, folder in (("macos-arm64.tar.gz", "mac"), ("win-cpu-x64.zip", "win")):
        out = dest / "llama.cpp" / folder
        if out.exists() and any(out.rglob("llama-server*")):
            continue
        out.mkdir(parents=True, exist_ok=True)
        arc = out / suffix
        fetch(llm.LLAMA_URL.format(tag=llm.LLAMA_TAG, suffix=suffix), arc, say, "llama.cpp")
        if suffix.endswith(".zip"):
            with zipfile.ZipFile(arc) as z:
                z.extractall(out)
        else:
            with tarfile.open(arc) as t:
                t.extractall(out, filter="tar")
        arc.unlink()
    print("models ready:", sum(f.stat().st_size for f in dest.rglob("*") if f.is_file()) // 1_000_000, "MB")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
