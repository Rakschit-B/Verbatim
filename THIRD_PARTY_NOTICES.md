# Third-party components

VERBATIM's own code is proprietary to Infinite Story LLP (see LICENSE). It uses, downloads or bundles the
following third-party components, which remain under their own licences; their notices must be kept.

| Component | Use | Licence |
|---|---|---|
| OpenAI Whisper model weights (via mlx-community / faster-whisper / sherpa-onnx conversions) | speech recognition | MIT |
| MLX, mlx-whisper (Apple) | Apple Silicon inference | MIT |
| faster-whisper, CTranslate2 (SYSTRAN / OpenNMT) | Windows/Intel inference | MIT |
| sherpa-onnx (k2-fsa) | ONNX runtime for Parakeet / diarisation | Apache-2.0 |
| NVIDIA Parakeet TDT 0.6B v2/v3 weights | speech recognition | CC-BY-4.0 (attribution: NVIDIA) |
| NVIDIA TitaNet small (speaker embeddings) | diarisation | CC-BY-4.0 (attribution: NVIDIA) |
| pyannote segmentation-3.0 | diarisation | MIT |
| Meta Omnilingual ASR 300M CTC (sherpa-onnx int8 export) | precise word timing (forced alignment) | Apache-2.0 |
| Supertonic 3 (Supertone Inc.; sherpa-onnx int8 export) | Voice Studio voices (10 voices × 31 languages) | code MIT; model OpenRAIL-M (use restrictions apply) |
| Google TranslateGemma 4B / 12B (GGUF quantisations) | Voice Studio offline translation | Gemma Terms of Use + Prohibited Use Policy |
| llama.cpp (ggml-org) | runs TranslateGemma locally | MIT |
| Kokoro-82M v1.0 (hexgrad; sherpa-onnx export) | Voice Studio stock voices | Apache-2.0 |
| OPUS-MT translation models via Argos Translate packages | Voice Studio offline translation | CC-BY-4.0 (models; attribution: Helsinki-NLP / OPUS-MT) |
| CTranslate2 (OpenNMT), SentencePiece (Google) | offline translation runtime | MIT / Apache-2.0 |
| Anthropic Claude API | optional cloud translation | Anthropic commercial terms (no code bundled) |
| Silero VAD v5 (bundled `assets/silero_vad.onnx`) | voice activity detection | MIT |
| ONNX Runtime (Microsoft) | inference | MIT |
| Qt for Python / PySide6 | user interface | LGPL-3.0 (dynamically linked, unmodified) |
| FFmpeg (system or imageio-ffmpeg build) | media decoding | LGPL/GPL depending on build — the imageio-ffmpeg binaries are GPL builds; ship the source offer or use a system FFmpeg if this matters for your distribution |
| openpyxl, python-docx, rapidfuzz, requests, keyring, cryptography, numpy | utilities | MIT / BSD / Apache-2.0 / PSF |
| ElevenLabs Scribe API | optional cloud engine | ElevenLabs terms of service (no code bundled) |
| Resemble AI Chatterbox Multilingual (ONNX export by onnx-community) | Expressive voices & voice cloning, 23 languages | MIT |
| ZipVoice (k2-fsa; sherpa-onnx int8 export) + Vocos 24 kHz vocoder | local English/Chinese voice cloning | Apache-2.0 (trained on the Emilia dataset — check its terms for commercial use) |
| UVR MDX-Net Voc FT (Ultimate Vocal Remover; sherpa-onnx export) | separating voice from music | MIT |
| tokenizers (Hugging Face) | Chatterbox text tokenizer | Apache-2.0 |
| pykakasi | Japanese reading for Chatterbox | GPL-3.0-or-later → optional, not bundled |
| ElevenLabs text-to-speech / voice cloning API | optional cloud voices (user's own key) | ElevenLabs terms of service (no code bundled) |
| Microsoft Azure AI Speech (Neural TTS REST API) | optional cloud voices (user's own key) | Microsoft terms (no code bundled) |
| ACE-Step 1.5 (code at the pinned commit + Ace-Step1.5 / acestep-5Hz-lm weights) | Music Studio — downloaded on first use | MIT |
| OpenVoice V2 (MyShell.ai; model code vendored in `engine_host/openvoice`, weights downloaded) | voice tone colour, singing conversion | MIT |
| PyTorch, torchaudio, transformers, diffusers, librosa (engine runtime, installed on first use) | engines | BSD / Apache-2.0 / ISC |
| python-build-standalone (Astral) | engine runtime interpreter | PSF + component licences |
| UTMOS22 (SpeechMOS implementation) · wav2vec2 SUPERB ER | quality scorecard | MIT · Apache-2.0 |
| OmniVoice (k2-fsa) — **legacy, opt-in, not bundled**; weights CC-BY-NC-4.0 (non-commercial) | legacy voice designer (being retired) | Apache-2.0 code / CC-BY-NC weights |
| Phosphor Icons 2.1 (glyph geometry in `verbatim/icons_phosphor.py`) | interface icons | MIT (© 2023 Phosphor Icons) |
| Manrope, JetBrains Mono, Mukta (`assets/fonts`, licence texts alongside) | interface typefaces | SIL Open Font License 1.1 |
| Qt Multimedia + Qt Multimedia Widgets (Qt for Python) and the FFmpeg libraries shipped with them | in-app audio/video player | LGPL-3.0 / LGPL-2.1 (dynamically linked, unmodified) |
| OpenCV (opencv-python-headless, includes its own FFmpeg build) | lip-sync image processing | Apache-2.0 (FFmpeg LGPL) |
| Wav2Lip-GAN 96 px weights (Prajwal et al.; ONNX export from the FaceFusion assets, downloaded on first use) | local lip-sync | research / non-commercial licence — **VERBATIM internal use only** |
| YOLO-face 8n weights (YOLOv8-based; ONNX from the FaceFusion assets, downloaded on first use) | face finding for lip-sync | AGPL-3.0 model — **internal use only** |
| Gemma 3 4B instruct (GGUF, downloaded on first use) | offline lyric writer | Gemma Terms of Use + Prohibited Use Policy |
| LatentSync 1.6 (ByteDance) — Cloud GPU server only, installed by `cloud/install.sh`, not bundled in the app | lip-sync in Video Localise | Apache-2.0 |
| TIGER-DnR (JusperLee/TIGER weights; 7 MB int8 ONNX export by audiojs/neural-separate, downloaded on first use) | Extract Audio — dialogue / music / effects | Apache-2.0 weights · MIT export scripts |
| Fish Audio S2 Pro (MLX conversion by mlx-community, downloaded on first use, optional) | HD voices on Apple Silicon | Fish Audio Research Licence — **internal, non-commercial use only** |
| Qwen3-TTS 1.7B CustomVoice / VoiceDesign / Base (Alibaba Qwen; MLX conversions on Mac) — downloaded on first use, optional | HD voices, voice design | Apache-2.0 |
| mlx-audio (Blaizzy) · qwen-tts (Qwen) — installed into the HD voice runtime on first use | HD voice engines | MIT · Apache-2.0 |
| Gemma 3 12B instruct (GGUF, downloaded on first use, optional) | stronger offline lyric writer | Gemma Terms of Use + Prohibited Use Policy |
| `tests/data/jfk.flac` (from openai/whisper tests) | test fixture | MIT |

No code from MacWhisper, TurboScribe, Fireflies, Cockatoo, Suno or ElevenLabs' proprietary services is included;
those products were studied only for publicly documented features and workflows.

## Added in 3.12

| Component | Use | Licence |
|---|---|---|
| Voicebox (jamiepine/voicebox) — approach for reference-audio cleaning, run-on detection and output trimming, reimplemented in `verbatim/voicequality.py` | voice cloning quality | MIT |
| VoxCPM2 (OpenBMB), `voxcpm` package and `openbmb/VoxCPM2` weights | HD cloning, voice design, 30 languages | Apache-2.0 |
| 3D-Speaker CAM++ speaker-verification model (sherpa-onnx export) | voice-similarity check of generated takes | Apache-2.0 |
| Microsoft Authentication Library for Python (msal) | Infinite Story sign-in, admin hub | MIT |

VoiceStudio (debpalash/VoiceStudio) is AGPL-3.0. None of its code is included in VERBATIM; its public feature
descriptions were used only as product ideas (speech review with retakes, inline pause/speed tags, storage
clean-up). Ideas are not covered by copyright; code would be, so it was not copied.

### Voicebox — MIT License

Copyright (c) 2026 Voicebox Contributors

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
documentation files (the "Software"), to deal in the Software without restriction, including without limitation
the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to
permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of
the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE
WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR
COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

## Added in 3.12 (repos 3–4)

| Component | Use | Licence |
|---|---|---|
| GPT-SoVITS (RVC-Boss), downloaded as source at commit 6d51ffce into the "sovits" runtime; lj1995/GPT-SoVITS base models | personal voice models (fine-tuning) | MIT (code); base models per their model card |
| fish-speech (Fish Audio) — not bundled; VERBATIM talks to a fish-speech server the user runs | Fish Audio server engine (Drama 3 / S2-Pro) | Fish Audio Community License (commercial use only below USD 500,000 annual revenue); S2-Pro weights: Fish Audio Research License (non-commercial) |
| Cloudflare Workers (access relay, deployed by Infinite Story) | team access requests and check-ins | Cloudflare terms (no code bundled) |

GPT-SoVITS — MIT License — Copyright (c) 2024 RVC-Boss. Permission is hereby granted, free of charge, to any person
obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software
without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute,
sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so,
subject to the following conditions: The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software. THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND.
