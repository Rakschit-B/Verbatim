# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Live call recording and transcription (3.9).

Like Teams' live transcript, in three passes:
  1. Captions — every phrase is transcribed a moment after it is spoken (voice-activity endpointing, Parakeet on
     this computer). Each phrase is attributed "You" (your microphone) or "Call" (the computer's sound).
  2. Rolling re-check — every few phrases the last ~40 s are decoded again in one piece; with more context the
     engine fixes words, and changed phrases are marked as corrected.
  3. Final — when you stop, the whole recording goes through the full Transcribe pipeline (cross-check engine,
     speakers, vocabulary), and you see what changed before you share it.

Capture:
  • microphone — PortAudio (sounddevice), Mac and Windows
  • computer sound — macOS 13+: ScreenCaptureKit (asks for "Screen & System Audio Recording" permission once);
    Windows: WASAPI loopback of the default speakers (PyAudioWPatch); or any loopback device (e.g. BlackHole).
The recording is kept as a stereo WAV: left = you, right = the call.
"""
from __future__ import annotations

import json
import queue
import re
import sys
import threading
import time
import wave
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

import numpy as np

SR = 48000          # recording rate
ASR_SR = 16000
IS_MAC = sys.platform == "darwin"
IS_WIN = sys.platform.startswith("win")


# ------------------------------------------------------------------ sources

@dataclass
class Source:
    id: str          # "mic:<index>" | "sys:mac" | "sys:wasapi" | "dev:<index>" (any input device, e.g. a loopback)
    name: str
    kind: str        # "mic" | "system"


def mac_system_audio_available() -> tuple[bool, str]:
    if not IS_MAC:
        return False, "Mac only"
    try:
        import platform

        if int(platform.mac_ver()[0].split(".")[0] or 0) < 13:
            return False, "needs macOS 13 or later"
        import ScreenCaptureKit  # noqa: F401
        return True, ""
    except Exception as exc:  # noqa: BLE001
        return False, f"ScreenCaptureKit not available ({exc})"


def sources() -> tuple[list[Source], list[Source]]:
    """(microphones, computer-sound sources)."""
    mics, system = [], []
    try:
        import sounddevice as sd

        default_in = sd.default.device[0] if sd.default.device else -1
        for i, d in enumerate(sd.query_devices()):
            if d.get("max_input_channels", 0) <= 0:
                continue
            name = d["name"]
            if re.search(r"blackhole|loopback|soundflower|stereo mix|vb-audio|cable output|what u hear", name, re.I):
                system.append(Source(f"dev:{i}", f"{name} (loopback device)", "system"))
            else:
                mics.append(Source(f"mic:{i}", name + ("  · default" if i == default_in else ""), "mic"))
        mics.sort(key=lambda s: "default" not in s.name)
    except Exception:  # noqa: BLE001
        pass
    ok, _ = mac_system_audio_available()
    if ok:
        system.insert(0, Source("sys:mac", "This Mac's sound (calls, meetings, videos)", "system"))
    if IS_WIN:
        try:
            import pyaudiowpatch  # noqa: F401
            system.insert(0, Source("sys:wasapi", "This PC's speakers (calls, meetings, videos)", "system"))
        except Exception:  # noqa: BLE001
            pass
    return mics, system


# ------------------------------------------------------------------ capture back-ends (push float32 frames, any rate)

class _Feed:
    """Thread-safe buffer of (rate, frames[n, ch]) blocks from one source."""

    def __init__(self, label: str):
        self.label = label
        self.q: queue.Queue = queue.Queue()
        self.rate = SR
        self.error = ""
        self.level = 0.0

    def push(self, a: np.ndarray, rate: int):
        a = np.asarray(a, dtype=np.float32)
        if a.ndim == 1:
            a = a[:, None]
        self.rate = int(rate)
        self.level = float(np.sqrt((a ** 2).mean() + 1e-12))
        self.q.put(a.mean(1))

    def drain(self) -> np.ndarray:
        parts = []
        while True:
            try:
                parts.append(self.q.get_nowait())
            except queue.Empty:
                break
        if not parts:
            return np.zeros(0, np.float32)
        x = np.concatenate(parts)
        if self.rate != SR:
            x = _resample(x, self.rate, SR)
        return x

    def start(self):
        pass

    def stop(self):
        pass


def _resample(x: np.ndarray, a: int, b: int) -> np.ndarray:
    if a == b or len(x) == 0:
        return x.astype(np.float32)
    from math import gcd

    try:
        from scipy.signal import resample_poly

        g = gcd(a, b)
        return resample_poly(x, b // g, a // g).astype(np.float32)
    except Exception:  # noqa: BLE001
        n = int(round(len(x) * b / a))
        return np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)


class _SoundDeviceFeed(_Feed):
    def __init__(self, index: int, label: str):
        super().__init__(label)
        self.index = index
        self.stream = None

    def start(self):
        import sounddevice as sd

        info = sd.query_devices(self.index)
        rate = int(info.get("default_samplerate") or SR)
        ch = max(1, min(2, int(info.get("max_input_channels", 1))))

        def cb(indata, frames, t, status):  # noqa: ARG001
            self.push(indata.copy(), rate)

        self.stream = sd.InputStream(device=self.index, samplerate=rate, channels=ch, dtype="float32",
                                     blocksize=int(rate * 0.05), callback=cb)
        self.stream.start()

    def stop(self):
        if self.stream:
            self.stream.stop()
            self.stream.close()


class _WasapiLoopbackFeed(_Feed):
    """Windows: what the default speakers play (PyAudioWPatch)."""

    def __init__(self, label: str = "system"):
        super().__init__(label)
        self.pa = self.stream = None

    def start(self):
        import pyaudiowpatch as pa

        self.pa = pa.PyAudio()
        wasapi = self.pa.get_host_api_info_by_type(pa.paWASAPI)
        spk = self.pa.get_device_info_by_index(wasapi["defaultOutputDevice"])
        if not spk.get("isLoopbackDevice"):
            for lb in self.pa.get_loopback_device_info_generator():
                if spk["name"] in lb["name"]:
                    spk = lb
                    break
            else:
                raise RuntimeError("No loopback device for the default speakers was found.")
        rate, ch = int(spk["defaultSampleRate"]), int(spk["maxInputChannels"])

        def cb(data, frames, t, status):  # noqa: ARG001
            a = np.frombuffer(data, dtype=np.float32).reshape(-1, ch)
            self.push(a, rate)
            return (None, pa.paContinue)

        self.stream = self.pa.open(format=pa.paFloat32, channels=ch, rate=rate, input=True,
                                   input_device_index=spk["index"], frames_per_buffer=int(rate * 0.05),
                                   stream_callback=cb)
        self.stream.start_stream()

    def stop(self):
        try:
            if self.stream:
                self.stream.stop_stream()
                self.stream.close()
        finally:
            if self.pa:
                self.pa.terminate()


class _MacSystemFeed(_Feed):
    """macOS 13+: the computer's sound through ScreenCaptureKit (audio only; VERBATIM's own sound excluded)."""

    def __init__(self, label: str = "system"):
        super().__init__(label)
        self.stream = None
        self._out = None

    def start(self):
        import objc
        import CoreMedia as CM
        import ScreenCaptureKit as SCK
        from Foundation import NSObject
        from dispatch import dispatch_queue_create

        got, box = threading.Event(), {}

        def on_content(content, error):
            box["c"], box["e"] = content, error
            got.set()

        SCK.SCShareableContent.getShareableContentWithCompletionHandler_(on_content)
        if not got.wait(15) or box.get("c") is None:
            raise RuntimeError("macOS did not allow sound capture. Open System Settings › Privacy & Security › "
                               "Screen & System Audio Recording, switch VERBATIM on, then reopen VERBATIM. "
                               f"({box.get('e')})")
        displays = box["c"].displays()
        if not displays:
            raise RuntimeError("No display found to attach the sound capture to.")
        flt = SCK.SCContentFilter.alloc().initWithDisplay_excludingWindows_(displays[0], [])
        cfg = SCK.SCStreamConfiguration.alloc().init()
        cfg.setCapturesAudio_(True)
        cfg.setExcludesCurrentProcessAudio_(True)
        cfg.setSampleRate_(SR)
        cfg.setChannelCount_(2)
        cfg.setWidth_(2)
        cfg.setHeight_(2)
        cfg.setMinimumFrameInterval_(CM.CMTimeMake(1, 2))
        feed = self

        class _Out(NSObject, protocols=[objc.protocolNamed("SCStreamOutput")]):
            def stream_didOutputSampleBuffer_ofType_(self, stream, sbuf, kind):  # noqa: N802
                if kind != SCK.SCStreamOutputTypeAudio:
                    return
                try:
                    n = int(CM.CMSampleBufferGetNumSamples(sbuf))
                    bb = CM.CMSampleBufferGetDataBuffer(sbuf)
                    size = int(CM.CMBlockBufferGetDataLength(bb))
                    res = CM.CMBlockBufferCopyDataBytes(bb, 0, size, None)
                    data = res[1] if isinstance(res, tuple) else res
                    a = np.frombuffer(bytes(data), dtype=np.float32)
                    ch = max(1, len(a) // max(1, n))
                    a = a[: n * ch].reshape(ch, n).T          # non-interleaved (planar) float32
                    feed.push(a, SR)
                except Exception as exc:  # noqa: BLE001
                    feed.error = str(exc)

        self._out = _Out.alloc().init()
        self.stream = SCK.SCStream.alloc().initWithFilter_configuration_delegate_(flt, cfg, None)
        q = dispatch_queue_create(b"in.infinitestory.verbatim.audio", None)   # NULL attr = serial queue
        ok = self.stream.addStreamOutput_type_sampleHandlerQueue_error_(self._out, SCK.SCStreamOutputTypeAudio, q, None)
        if isinstance(ok, tuple) and not ok[0]:
            raise RuntimeError(f"Could not attach to the computer's sound: {ok[1]}")
        started, err = threading.Event(), {}

        def on_start(error):
            err["e"] = error
            started.set()

        self.stream.startCaptureWithCompletionHandler_(on_start)
        started.wait(10)
        if err.get("e") is not None:
            raise RuntimeError("macOS refused sound capture — allow VERBATIM under System Settings › Privacy & "
                               f"Security › Screen & System Audio Recording. ({err['e']})")

    def stop(self):
        if self.stream is not None:
            done = threading.Event()
            self.stream.stopCaptureWithCompletionHandler_(lambda e: done.set())
            done.wait(5)


class FileFeed(_Feed):
    """Plays a file into the recorder (tests, demos, or re-running a saved call)."""

    def __init__(self, path: str, label: str = "system", speed: float = 1.0):
        super().__init__(label)
        self.path, self.speed = path, speed
        self._stop = threading.Event()

    def start(self):
        from .voicelab import decode

        a = decode(self.path, SR, 1)[:, 0]

        def run():
            step = int(SR * 0.1)
            for i in range(0, len(a), step):
                if self._stop.is_set():
                    break
                self.push(a[i:i + step], SR)
                time.sleep(0.1 / self.speed)
        threading.Thread(target=run, daemon=True).start()

    def stop(self):
        self._stop.set()


def make_feed(src_id: str, label: str) -> _Feed:
    if src_id == "sys:mac":
        return _MacSystemFeed(label)
    if src_id == "sys:wasapi":
        return _WasapiLoopbackFeed(label)
    if src_id.startswith(("mic:", "dev:")):
        return _SoundDeviceFeed(int(src_id.split(":")[1]), label)
    if src_id.startswith("file:"):
        return FileFeed(src_id[5:], label, speed=50.0)
    raise ValueError(src_id)


# ------------------------------------------------------------------ live session

@dataclass
class Phrase:
    start: float
    end: float
    speaker: str
    text: str
    corrected: bool = False
    first: str = ""          # what the caption said first (before the re-check)


@dataclass
class LiveResult:
    folder: str
    wav: str
    phrases: list = field(default_factory=list)
    final: dict = field(default_factory=dict)
    changes: list = field(default_factory=list)


def asr_engine(lang: str):
    from .engines import build
    from .engines.sherpa import PARAKEET_V3_LANGS

    if lang in ("en", "", None):
        return build("parakeet", "parakeet-v2")
    if lang in PARAKEET_V3_LANGS:
        return build("parakeet", "parakeet-v3")
    return build("whisper", "large-v3-turbo")


class LiveSession:
    """Owns the capture feeds, the WAV writer and the two live ASR passes.

    on_phrase(index, Phrase, is_update) is called from a worker thread — route it to the UI with
    qt_workers.main_thread()."""

    def __init__(self, output_dir, mic: str = "", system: str = "", lang: str = "en", context: str = "",
                 on_phrase=None, on_status=None, title: str = ""):
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        safe = re.sub(r'[\\/:*?"<>|]+', " ", title).strip()
        self.folder = Path(output_dir) / "Live Calls" / (f"{stamp} {safe}".strip())
        self.folder.mkdir(parents=True, exist_ok=True)
        self.wav_path = self.folder / "call.wav"
        self.lang, self.context = lang or "en", context
        self.on_phrase = on_phrase or (lambda *a: None)
        self.on_status = on_status or (lambda m: None)
        self.feeds: dict[str, _Feed] = {}
        if mic:
            self.feeds["you"] = make_feed(mic, "you")
        if system:
            self.feeds["call"] = make_feed(system, "call")
        if not self.feeds:
            raise ValueError("Choose a microphone or the computer's sound.")
        self.phrases: list[Phrase] = []
        self._stop = threading.Event()
        self._you = np.zeros(0, np.float32)    # full-rate tracks, for attribution and the re-check
        self._call = np.zeros(0, np.float32)
        self._lock = threading.Lock()
        self.t0 = 0.0
        self.engine = None

    # -------------------------------------------------- run
    def start(self):
        for name, f in list(self.feeds.items()):
            try:
                f.start()
            except Exception as exc:  # noqa: BLE001
                self.feeds.pop(name)
                self.on_status(f"{'Computer sound' if name == 'call' else 'Microphone'} could not start: {exc}")
        if not self.feeds:
            raise RuntimeError("No audio source could start.")
        self._wav = wave.open(str(self.wav_path), "wb")
        self._wav.setnchannels(2)
        self._wav.setsampwidth(2)
        self._wav.setframerate(SR)
        self.t0 = time.time()
        self._mixer = threading.Thread(target=self._mix_loop, daemon=True)
        self._mixer.start()
        self._asr = threading.Thread(target=self._asr_loop, daemon=True)
        self._asr.start()

    def levels(self) -> dict:
        return {k: f.level for k, f in self.feeds.items()}

    def elapsed(self) -> float:
        return len(self._you) / SR if len(self._you) else (time.time() - self.t0 if self.t0 else 0.0)

    def _mix_loop(self):
        while not self._stop.is_set():
            time.sleep(0.25)
            self._pull()
        self._pull()

    def _pull(self):
        you = self.feeds["you"].drain() if "you" in self.feeds else None
        call = self.feeds["call"].drain() if "call" in self.feeds else None
        n = max(len(you) if you is not None else 0, len(call) if call is not None else 0)
        if not n:
            return
        y = np.zeros(n, np.float32)
        c = np.zeros(n, np.float32)
        if you is not None:
            y[:len(you)] = you
        if call is not None:
            c[:len(call)] = call
        with self._lock:
            self._you = np.concatenate([self._you, y])
            self._call = np.concatenate([self._call, c])
        pcm = (np.clip(np.stack([y, c], 1), -1, 1) * 32767).astype("<i2")
        self._wav.writeframes(pcm.tobytes())

    def _mono16(self, a: float, b: float) -> tuple[np.ndarray, float, float]:
        with self._lock:
            i, j = int(a * SR), int(b * SR)
            y, c = self._you[i:j], self._call[i:j]
        ey, ec = float(np.sqrt((y ** 2).mean() + 1e-12)), float(np.sqrt((c ** 2).mean() + 1e-12))
        mix = _resample(y + c, SR, ASR_SR)
        return mix, ey, ec

    def _transcribe(self, a: float, b: float) -> list[Phrase]:
        from .engines.base import DecodeOptions
        from .vocabulary import Vocabulary

        mix, _, _ = self._mono16(a, b)
        if len(mix) < ASR_SR * 0.3:
            return []
        opts = DecodeOptions(language=self.lang, vocabulary=Vocabulary.parse(self.context), context=self.context)
        t = self.engine.transcribe(mix, [(0.0, len(mix) / ASR_SR)], opts)
        out = []
        for s in t.segments:
            if not s.text.strip():
                continue
            s0, s1 = a + s.start, a + s.end
            _, ey, ec = self._mono16(s0, max(s1, s0 + 0.2))
            out.append(Phrase(round(s0, 2), round(s1, 2), "You" if ey > ec * 1.2 else "Call", s.text.strip()))
        return out

    def _asr_loop(self):
        try:
            self.on_status("Loading the speech engine…")
            self.engine = asr_engine(self.lang)
            self.on_status("Listening")
        except Exception as exc:  # noqa: BLE001
            self.on_status(f"Live captions are off ({exc}); the call is still being recorded.")
            return
        hop = int(0.02 * SR)
        seg_start, in_speech, silence, cursor = None, False, 0.0, 0.0
        since_recheck = 0
        while not self._stop.is_set() or cursor < len(self._you) / SR - 0.05:
            total = len(self._you) / SR
            if total - cursor < 0.2:
                if self._stop.is_set():
                    break
                time.sleep(0.1)
                continue
            with self._lock:
                blk = self._you[int(cursor * SR):int(total * SR)] + self._call[int(cursor * SR):int(total * SR)]
            nfr = len(blk) // hop
            if nfr == 0:
                time.sleep(0.05)
                continue
            fr = blk[:nfr * hop].reshape(nfr, hop)
            db = 20 * np.log10(np.sqrt((fr ** 2).mean(1)) + 1e-9)
            for k, d in enumerate(db):
                t = cursor + k * 0.02
                if d > -45:
                    if not in_speech:
                        in_speech, seg_start = True, max(0.0, t - 0.25)
                    silence = 0.0
                elif in_speech:
                    silence += 0.02
                    if silence >= 0.6 or t - seg_start >= 12.0:
                        self._emit(seg_start, t)
                        since_recheck += 1
                        in_speech, silence = False, 0.0
                if in_speech and t - seg_start >= 12.0:
                    self._emit(seg_start, t)
                    since_recheck += 1
                    seg_start = t
            cursor += nfr * 0.02
            if since_recheck >= 3:
                since_recheck = 0
                self._recheck(cursor)
        if in_speech and seg_start is not None:
            self._emit(seg_start, len(self._you) / SR)
        self._recheck(len(self._you) / SR)

    def _emit(self, a: float, b: float):
        try:
            for p in self._transcribe(a, b):
                self.phrases.append(p)
                self.on_phrase(len(self.phrases) - 1, p, False)
        except Exception as exc:  # noqa: BLE001
            self.on_status(f"A phrase could not be transcribed: {exc}")

    def _recheck(self, now: float, window: float = 40.0):
        """Decode the last `window` seconds in one piece and fix phrases whose words changed."""
        old = [p for p in self.phrases if p.start >= now - window]
        if len(old) < 2:
            return
        a = old[0].start
        try:
            new = self._transcribe(max(0.0, a - 0.1), now)
        except Exception:  # noqa: BLE001
            return
        for p in old:
            mid = (p.start + p.end) / 2
            words = [n.text for n in new if n.start < p.end and n.end > p.start]
            if not words:
                continue
            txt = " ".join(words) if len(words) > 1 else words[0]
            best = min(new, key=lambda n: abs((n.start + n.end) / 2 - mid))
            txt = best.text if len(words) > 1 and abs(len(best.text) - len(p.text)) < len(txt) - len(p.text) else txt
            if _norm(txt) != _norm(p.text) and abs(len(txt) - len(p.text)) < max(20, len(p.text)):
                if not p.corrected:
                    p.first = p.text
                p.text, p.corrected = txt, True
                self.on_phrase(self.phrases.index(p), p, True)

    def stop(self):
        self._stop.set()
        for f in self.feeds.values():
            try:
                f.stop()
            except Exception:  # noqa: BLE001
                pass
        time.sleep(0.4)
        if getattr(self, "_mixer", None):
            self._mixer.join(3)
        try:
            self._wav.close()
        except Exception:  # noqa: BLE001
            pass

    def join_captions(self, timeout: float = 120.0):
        """After stop(): let the caption thread finish the last phrases and the last re-check."""
        if getattr(self, "_asr", None):
            self._asr.join(timeout)

    def save_live(self) -> Path:
        p = self.folder / "live captions.json"
        p.write_text(json.dumps([asdict(x) for x in self.phrases], ensure_ascii=False, indent=1), encoding="utf-8")
        txt = self.folder / "live captions.txt"
        txt.write_text("\n".join(f"[{_ts(x.start)}] {x.speaker}: {x.text}" for x in self.phrases), encoding="utf-8")
        return p


def _norm(s: str) -> str:
    return re.sub(r"[^\w ]+", "", s.lower()).strip()


def _ts(t: float) -> str:
    t = int(t)
    return f"{t // 3600:02d}:{t % 3600 // 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60:02d}:{t % 60:02d}"


# ------------------------------------------------------------------ the final pass

def finalize(session_folder: str | Path, settings, phrases: list[Phrase], context: str = "", progress=None) -> dict:
    """Run the full Transcribe pipeline on the recording and list what changed from the live captions."""
    from copy import copy
    from difflib import SequenceMatcher

    from .pipeline import transcribe_file

    folder = Path(session_folder)
    wav = folder / "call.wav"
    s = copy(settings)
    try:
        s.output_dir = str(folder)
    except Exception:  # noqa: BLE001
        pass
    if context:
        s.vocabulary = (getattr(s, "vocabulary", "") or "") + "\n" + context
    res = transcribe_file(wav, s, progress)
    from .exporters import export_all

    (folder / "Final transcript").mkdir(parents=True, exist_ok=True)
    res.outputs = export_all(res, folder, list(getattr(s, "formats", ["docx", "txt", "srt"]) or ["docx", "txt"]), s,
                             dest=folder / "Final transcript")
    final_text = res.transcript.text if res.transcript else ""
    live_text = " ".join(p.text for p in phrases)
    a, b = live_text.split(), final_text.split()
    changes = []
    for tag, i1, i2, j1, j2 in SequenceMatcher(a=[w.lower().strip(".,!?") for w in a],
                                               b=[w.lower().strip(".,!?") for w in b], autojunk=False).get_opcodes():
        if tag != "equal":
            changes.append({"live": " ".join(a[i1:i2]), "final": " ".join(b[j1:j2])})
    out = {"outputs": dict(getattr(res, "outputs", {}) or {}), "changes": changes[:500],
           "live_words": len(a), "final_words": len(b)}
    (folder / "corrections.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def history(output_dir) -> list[Path]:
    root = Path(output_dir) / "Live Calls"
    return sorted((p for p in root.glob("*") if (p / "call.wav").exists()), key=lambda p: p.stat().st_mtime,
                  reverse=True) if root.exists() else []
