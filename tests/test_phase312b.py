# Copyright © 2026 Infinite Story LLP. All rights reserved.
"""3.12 (repos 3–4): team access by approval (+ the relay worker), Fish Audio server and one-pass scenes,
GPT-SoVITS personal voice models."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).parents[1]
JFK = Path(__file__).parent / "data" / "jfk.flac"


@pytest.fixture
def mem_keyring(monkeypatch):
    import keyring
    from keyring.backend import KeyringBackend

    class Mem(KeyringBackend):
        priority = 1
        d: dict = {}

        def get_password(self, a, b):
            return Mem.d.get((a, b))

        def set_password(self, a, b, p):
            Mem.d[(a, b)] = p

        def delete_password(self, a, b):
            Mem.d.pop((a, b), None)
    old = keyring.get_keyring()
    keyring.set_keyring(Mem())
    yield Mem.d
    keyring.set_keyring(old)


def _two_computers(tmp_path, monkeypatch, mem):
    """Switch between the admin's and a new person's computer (separate data folders and keychains)."""
    from verbatim import platform_info, teamaccess

    dirs = {"admin": tmp_path / "admin", "user": tmp_path / "user"}
    for d in dirs.values():
        d.mkdir()
    chains = {"admin": {}, "user": {}}

    def as_(who):
        mem.clear()
        mem.update(chains[who])
        monkeypatch.setattr(platform_info, "user_data_dir", lambda: dirs[who])
        as_.who = who

    def save():
        chains[as_.who] = dict(mem)
    as_("admin")
    pub = teamaccess.create_admin_key()
    save()
    return as_, save, pub


def test_grants_codes_and_forgery(tmp_path, monkeypatch, mem_keyring):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    from verbatim import teamaccess as ta

    as_, save, pub = _two_computers(tmp_path, monkeypatch, mem_keyring)
    base = ta.config
    monkeypatch.setattr(ta, "config", lambda: {**base(), "relay": "", "admin_keys": [pub]})
    as_("user")
    with pytest.raises(ValueError):
        ta.request_code("someone@gmail.com", "X")
    code = ta.request_code("priya@infinitestory.in", "Priyā")
    save()
    assert not ta.valid()
    as_("admin")
    assert ta.is_admin()
    req = ta.read_request_code(code)
    grant = ta.approve(req)
    as_("user")
    assert ta.accept_grant(grant)["email"] == "priya@infinitestory.in" and ta.valid()
    fake = ta.make_grant(Ed25519PrivateKey.generate(), "priya@infinitestory.in", "P", ta.device_id(),
                         ta.device_pub(), 30)
    assert ta.check_grant(fake) is None
    tampered = grant.split(".")
    tampered[1] = tampered[1][:-2] + ("AA" if tampered[1][-2:] != "AA" else "BB")
    assert ta.check_grant(".".join(tampered)) is None
    other_device = ta.make_grant(ta._priv(ta.unb64u(mem_keyring.get(ta.KEYRING_DEVICE) or ta.b64u(ta._new_key()))),
                                 "x@infinitestory.in", "", "ffffffffffffffff", "", 30)
    assert ta.check_grant(other_device) is None
    with pytest.raises(ValueError):
        ta.read_request_code(code[:-4] + "AAAA")


def test_relay_end_to_end_with_worker(tmp_path, monkeypatch, mem_keyring):
    """The real Cloudflare Worker code, run under Node with an in-memory KV."""
    if not shutil.which("node"):
        pytest.skip("node not installed")
    from verbatim import teamaccess as ta

    as_, save, pub = _two_computers(tmp_path, monkeypatch, mem_keyring)
    wd = tmp_path / "relay"
    wd.mkdir()
    shutil.copy(ROOT / "cloud/access-relay/worker.js", wd / "worker.mjs")
    (wd / "serve.mjs").write_text('''
import http from "node:http"; import worker from "./worker.mjs";
const store = new Map();
const KV = { async get(k){return store.has(k)?store.get(k):null}, async put(k,v){store.set(k,v)},
  async list({prefix}){return {keys:[...store.keys()].filter(k=>k.startsWith(prefix)).map(name=>({name})),
  list_complete:true}} };
const env = { ACCESS: KV, ADMIN_KEYS: process.env.ADMIN_KEYS, DOMAINS: "infinitestory.in", EMAILS: "rakschit@gmail.com" };
http.createServer(async (req,res)=>{ let d=""; req.on("data",c=>d+=c); req.on("end", async ()=>{
  const r = new Request("http://x"+req.url,{method:req.method,headers:req.headers,body:req.method==="POST"?d:undefined});
  Object.defineProperty(r,"cf",{value:{city:"Gurugram",region:"Haryana",country:"IN"}});
  const o = await worker.fetch(r, env); res.writeHead(o.status,{"content-type":"application/json"});
  res.end(await o.text()); }); }).listen(Number(process.env.PORT));''')
    port = 18000 + os.getpid() % 1000
    srv = subprocess.Popen(["node", "serve.mjs"], cwd=wd, env={**os.environ, "PORT": str(port), "ADMIN_KEYS": pub})
    base = ta.config
    monkeypatch.setattr(ta, "config", lambda: {**base(), "relay": f"http://127.0.0.1:{port}", "admin_keys": [pub]})
    try:
        time.sleep(1.0)
        as_("user")
        ta.request_access("priya@infinitestory.in", "Priya")
        assert ta.poll() == "pending" and not ta.valid()
        save()
        as_("admin")
        ov = ta.admin_overview()
        r = ov["requests"][0]
        assert r["email"] == "priya@infinitestory.in" and ta.where(r) == "Gurugram, Haryana, IN"
        assert "grant" not in r
        ta.approve(r)
        as_("user")
        assert ta.poll() == "approved" and ta.valid() and ta.checkin() == "ok"
        save()
        as_("admin")
        d = ta.admin_overview()["devices"][0]
        assert d["last_seen"] and d["history"][0]["city"] == "Gurugram"
        ta.revoke(d["device_id"])
        as_("user")
        assert ta.checkin() == "revoked" and not ta.valid()
        mem_keyring[ta.KEYRING_ADMIN] = ta.b64u(ta._new_key())          # a stranger's "admin" key
        with pytest.raises(RuntimeError):
            ta.admin_overview()
    finally:
        srv.terminate()


def test_offline_window(tmp_path, monkeypatch, mem_keyring):
    from verbatim import teamaccess as ta

    as_, save, pub = _two_computers(tmp_path, monkeypatch, mem_keyring)
    base = ta.config
    monkeypatch.setattr(ta, "config", lambda: {**base(), "relay": "http://127.0.0.1:9", "admin_keys": [pub],
                                               "offline_days": 30})
    as_("user")
    code = ta.request_code("amit@infinitestory.in", "Amit")
    save()
    as_("admin")
    g = ta.make_grant(ta.admin_key(), "amit@infinitestory.in", "Amit", ta.read_request_code(code)["device_id"],
                      ta.read_request_code(code)["device_pub"], 365)
    as_("user")
    ta.accept_grant(g)
    assert ta.valid() and ta.checkin() == "offline" and ta.valid()
    st = ta.state()
    st["last_ok"] = time.time() - 31 * 86400
    ta._save_state(st)
    assert not ta.valid()


def test_signin_dialog_and_admin_dialog(tmp_path, monkeypatch, mem_keyring):
    from PySide6.QtWidgets import QApplication

    from verbatim import gui, teamaccess as ta

    QApplication.instance() or gui._app()
    as_, save, pub = _two_computers(tmp_path, monkeypatch, mem_keyring)
    base = ta.config
    monkeypatch.setattr(ta, "config", lambda: {**base(), "relay": "", "admin_keys": [pub]})
    from verbatim.gui_signin import SignInDialog
    from verbatim.gui_teamaccess import TeamAccessDialog

    as_("user")
    d = SignInDialog()
    d.name.setText("Priya")
    d.email.setText("priya@infinitestory.in")
    d.make_code()
    code = d.mycode.toPlainText()
    assert code.startswith("VBR1.") and not d.req.isEnabled()        # no relay in this build → codes
    save()
    as_("admin")
    a = TeamAccessDialog()
    a.code_in.setPlainText(code)
    monkeypatch.setattr("PySide6.QtWidgets.QMessageBox.question", lambda *x, **k: 0x00004000)   # Yes
    a.approve_code()
    grant = a.code_out.toPlainText()
    assert grant.startswith("VBG1.")
    as_("user")
    d.grant.setPlainText(grant)
    d.use_grant()
    assert ta.valid()


# ------------------------------------------------------------------ Fish Audio server
class _FishHandler:
    calls: list = []


def _fish_server(port):
    import http.server
    import io
    import threading

    import soundfile as sf

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"status":"ok"}')

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            _FishHandler.calls.append((body, self.headers.get("authorization")))
            buf = io.BytesIO()
            sf.write(buf, (0.2 * np.sin(np.arange(44100) / 9)).astype(np.float32), 44100, format="WAV")
            self.send_response(200)
            self.send_header("content-type", "audio/wav")
            self.end_headers()
            self.wfile.write(buf.getvalue())
    s = http.server.HTTPServer(("127.0.0.1", port), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


def test_fish_server_clone_and_scene(tmp_path, monkeypatch, mem_keyring):
    from verbatim import fishserver, hdvoice, platform_info, settings, voicelab
    from verbatim.settings import Settings

    monkeypatch.setattr(platform_info, "user_data_dir", lambda: tmp_path)
    monkeypatch.setattr(settings, "user_data_dir", lambda: tmp_path)
    monkeypatch.setattr(voicelab, "transcribe_clip", lambda *a, **k: "hello there")
    port = 19000 + os.getpid() % 1000
    srv = _fish_server(port)
    try:
        fishserver.set_server(f"http://127.0.0.1:{port}", "secret-key")
        fishserver._HEALTH.clear()
        s = Settings.load()
        s.fish_licence_ok = False
        s.save()
        assert not hdvoice.clone_ok("fishserver", "hi")                 # licence switched off
        s.fish_licence_ok = True
        s.save()
        assert hdvoice.clone_ok("fishserver", "hi")
        a = voicelab.create_from_recording(str(JFK), "Narrator A", "male", consent_id="c1", remove_music=False)
        b = voicelab.create_from_recording(str(JFK), "Narrator B", "male", consent_id="c2", remove_music=False)
        a.engine = "fishserver"
        voicelab.save(a)
        _FishHandler.calls.clear()
        audio, sr = hdvoice._speak_once("Hello [whisper] world.", "hi", "hd:my:" + a.slug, {}, 0)
        body, auth = _FishHandler.calls[-1]
        assert sr == 44100 and len(audio) == 44100 and auth == "Bearer secret-key"
        assert body["references"][0]["text"] == "hello there" and len(body["references"][0]["audio"]) > 1000
        _FishHandler.calls.clear()
        hdvoice.speak_scene([("hd:my:" + a.slug, "Hi there."), ("hd:my:" + b.slug, "Hello!"),
                             ("hd:my:" + a.slug, "Ready?")], "en")
        body, _ = _FishHandler.calls[-1]
        assert body["text"] == "<|speaker:0|>Hi there. <|speaker:1|>Hello! <|speaker:0|>Ready?"
        assert {r["speaker"] for r in body["references"]} == {0, 1}
    finally:
        srv.shutdown()
        fishserver._HEALTH.clear()


def test_dialogue_scene_grouping(monkeypatch, tmp_path):
    from verbatim import dub, hdvoice, platform_info, voiceover
    from verbatim.tts import SAMPLE_RATE

    monkeypatch.setattr(platform_info, "user_data_dir", lambda: tmp_path / "ud")
    monkeypatch.setattr(hdvoice, "scene_ready", lambda lang: True)
    scenes = []

    def fake_scene(lines, lang):
        scenes.append(lines)
        n = sum(len(t) for _v, t in lines) * 800
        return (0.2 * np.sin(np.arange(n) / 9)).astype(np.float32), SAMPLE_RATE
    monkeypatch.setattr(hdvoice, "speak_scene", fake_scene)

    class S:
        quality = "studio"

        def speak(self, *a, **k):
            raise AssertionError("scene lines must not be read one by one")
    script = "Asha: Did you hear that?\nRavi: Hear what?\nAsha: The door. Someone is here."
    res = voiceover.create(voiceover.Request(script=script, title="scene", voice="st:6", music="none",
                                             cast={"Asha": "hd:my:asha", "Ravi": "hd:my:ravi"}),
                           str(tmp_path / "o"), None, synth=S())
    assert len(scenes) == 1 and [v for v, _t in scenes[0]] == ["hd:my:asha", "hd:my:ravi", "hd:my:asha"]
    job = json.loads(next(Path(res["folder"]).rglob("*.voice.json")).read_text())
    starts = [ln["start"] for ln in job["lines"]]
    assert starts == sorted(starts) and len(starts) == 3
    _ = dub


# ------------------------------------------------------------------ GPT-SoVITS personal models
def test_personal_model_dataset_and_routing(monkeypatch, tmp_path):
    from verbatim import hdvoice, platform_info, sovits, voicelab

    monkeypatch.setattr(platform_info, "user_data_dir", lambda: tmp_path)
    monkeypatch.setattr(voicelab, "transcribe_clip", lambda *a, **k: "and so my fellow americans")
    cv = voicelab.create_from_recording(str(JFK), "JFK", "male", consent_id="c1", remove_music=False)
    meta = sovits.build_dataset(cv, [str(JFK)] * 3, min_s=2.0)
    assert meta["rows"] and meta["seconds"] > 5
    lf = sovits.list_file(cv).read_text().strip().splitlines()
    assert lf[0].endswith("|jfk|en|and so my fellow americans") and (sovits.model_dir(cv) / "dataset" / "wavs" /
                                                                    lf[0].split("|")[0]).exists()
    with pytest.raises(ValueError):
        sovits.train(cv)                                                # under a minute of speech
    calls = {}

    class FakeHost:
        def request(self, op, progress, **req):
            calls[op] = req
            w = Path(req.get("weights_dir", tmp_path))
            w.mkdir(parents=True, exist_ok=True)
            (w / "m_e8.pth").write_text("x")
            (w / "m-e15.ckpt").write_text("y")
            return {"gpt": str(w / "m-e15.ckpt"), "sovits": str(w / "m_e8.pth"), "elapsed": 60}
    meta["seconds"] = 120
    sovits.save_dataset(cv, {**meta, "rows": meta["rows"] * 20})
    monkeypatch.setattr(sovits, "ensure_pretrained", lambda p=None: tmp_path / "gsv")
    from verbatim import runtimes

    monkeypatch.setattr(runtimes.EngineHost, "get", classmethod(lambda cls, name, progress=None: FakeHost()))
    info = sovits.train(cv)
    assert sovits.ready(cv) and calls["sovits_train"]["exp_name"] == "vbtm-jfk" and info["seconds"] > 60
    cv = voicelab.get(cv.id)
    cv.engine = "personal"
    voicelab.save(cv)
    monkeypatch.setattr(sovits, "speak", lambda c, text, lang, speed=1.0, seed=0: (np.zeros(100, np.float32), 32000))
    a, sr = hdvoice._speak_once("Hello.", "en", "hd:my:" + cv.slug, {}, 0)
    assert sr == 32000
    with pytest.raises(ValueError):
        cv.lang = "hi"
        sovits.train(cv)


def test_sovits_engine_pipeline_order(monkeypatch, tmp_path):
    sys.path.insert(0, str(ROOT / "engine_host"))
    import engines_sovits as es

    root = tmp_path / "gsv"
    (root / "GPT_SoVITS/configs").mkdir(parents=True)
    (root / "GPT_SoVITS/configs/s2.json").write_text(json.dumps({"train": {}, "model": {}, "data": {}}))
    (root / "GPT_SoVITS/configs/s1longer-v2.yaml").write_text("train: {}\n")
    ran = []

    def fake_run(r, script, env, progress, frac, label, args=()):
        ran.append(script)
        opt = Path(env.get("opt_dir", tmp_path / "exp" / "e"))
        if "1-get-text" in script:
            (opt / "2-name2text-0.txt").write_text("a.wav\tph\tw\ttext\n")
        if "3-get-semantic" in script:
            (opt / "6-name2semantic-0.tsv").write_text("a.wav\t1 2 3\n")
        if "s2_train" in script:
            cfg = json.loads(Path(args[1]).read_text())
            assert cfg["train"]["pretrained_s2G"].endswith("s2G2333k.pth") and cfg["data"]["exp_dir"]
            (Path(cfg["save_weight_dir"]) / "e_e8_s10.pth").write_text("x")
        if "s1_train" in script:
            import yaml

            c = yaml.safe_load(Path(args[1]).read_text())
            assert c["train_semantic_path"].endswith("6-name2semantic.tsv")
            (Path(c["train"]["half_weights_save_dir"]) / "e-e15.ckpt").write_text("y")
    monkeypatch.setattr(es, "_run", fake_run)
    monkeypatch.setattr(es, "shims", lambda: None)
    out = es.train({"root": str(root), "list_file": "l", "wav_dir": "w", "exp_name": "e",
                    "exp_root": str(tmp_path / "exp")}, lambda f, m: None)
    assert [Path(s).name for s in ran] == ["1-get-text.py", "2-get-hubert-wav32k.py", "3-get-semantic.py",
                                           "s2_train.py", "s1_train.py"]
    assert out["gpt"].endswith("e-e15.ckpt") and out["sovits"].endswith("e_e8_s10.pth")
    sem = (tmp_path / "exp" / "e" / "6-name2semantic.tsv").read_text().splitlines()
    assert sem[0] == "item_name\tsemantic_audio"
