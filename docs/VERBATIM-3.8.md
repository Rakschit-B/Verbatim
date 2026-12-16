# VERBATIM 3.8 — Extract Audio, Voiceover lanes, HD voices, reference-track music, Learning library

© 2026 Infinite Story LLP — internal build.

## 1. Fixed: video transcription and extraction stopping

The 3.7 log on the Mac showed `QObject::setParent: Cannot set parent, new parent is in a different thread` and then
`NSWindow should only be instantiated on the main thread!`. When a background job finished, its callback ran on the
worker thread and built window widgets there, so macOS ended the app. It happened at the end of every long job, so
transcribing a video or extracting its audio looked as if it failed.

* `qt_workers.main_thread()` / `connect_main()` run every worker callback on the interface thread, through a
  queued invoker created at start-up.
* `Job.progress/done/fail` hop to the interface thread themselves, so any code may call them.
* Every page (Transcribe, Voice Studio, Music, Video Localise, Feature Film, Voiceover, updates, model downloads)
  now connects through the bridge. A test proves callbacks arrive on the interface thread.
* A video with no sound track now says so in plain words. A Mac screen recording has sound only if a microphone
  was chosen before recording.
* The missing "Segoe UI" font lookup (about 0.5 s per window on the Mac) is gone.

## 2. Extract Audio (new add-on)

Drop in any video. You can get:

| Lane | Engine | Notes |
|---|---|---|
| Full sound track | FFmpeg | Exactly as it is: 24-bit WAV plus 320 kbps MP3 |
| Dialogue / voice-over · Music · Sound effects | TIGER-DnR (Apache-2.0, 7 MB int8 ONNX) | Trained on film and TV sound tracks. Median SNR is 12.7 / 10.2 / 8.0 dB. It runs on the CPU at about twice real time; stereo is optional. |
| Vocals · Instrumental | UVR MDX-Net | Best for songs |

Each lane plays in the player bar and downloads as MP3 or WAV. "Download all" saves every lane at once. Each lane's
⋯ menu sends it to Transcribe, to a Voiceover lane, or to the Learning library. The Transcribe queue's row menu
also has "Extract audio".

The pipeline matches `TIGERDNR.wav_chunk_inference` as ported by audiojs. The input is mono 44.1 kHz audio, and the
STFT uses n 2048, hop 512, a periodic Hann window, centred, unnormalised. Audio is cut into 12 s segments every 4 s,
zero-padded by 8 s at each end, and the segment outputs are averaged where they overlap. A test checks that the
STFT round trip is exact and that the stems land on the right channels, using a stand-in model.

## 3. Voiceover: lanes and HD voices

**Lanes.** A voiceover is now a small multitrack session with four lanes: Voice, Music, Beats and SFX.
`<folder>/session.json` holds each lane's file, level, mute, offset and "dip under the voice" setting.

* Replacing or re-generating one lane never touches the others. The mix re-renders in a second or two.
* Music and beats dip under speech with a smoothed speech envelope (60 ms attack, 600 ms release, gaps under
  250 ms bridged), so they breathe instead of pumping.
* The master uses FFmpeg loudnorm, I = −16 LUFS, true peak −1.5 dB.
* You can download each stem, the full mix (MP3/WAV) and a stems ZIP (with session.json).

**Beats** are synthesised drum kits in six styles: Corporate pulse, Lo-fi, Hip-hop, Cinematic pulse, Electronic and
Indian groove (dholak). **SFX packs** (Subtle transitions, Trailer hits, Tech/UI) place a swell or riser before the
first word, a transition in each paragraph pause, and an accent on the last word. Any lane can instead be your own
file, one of your songs, or an extracted stem.

**HD voices** are optional and installed with "Get HD voices…":

| Engine | Where | Why |
|---|---|---|
| Fish Audio S2 Pro | Apple Silicon (MLX) | The top open-weight model on the Speech Arena. 80+ languages. Inline acting tags such as [excited], [whisper] and [sigh], the same idea as ElevenLabs v3. Clones your consented voices. Research licence: internal use only. |
| Qwen3-TTS 1.7B CustomVoice | Mac (MLX) and PC (PyTorch) | 9 premium voices, each line given an acting note from the direction (warm, urgent, whisper…) |
| Qwen3-TTS 1.7B VoiceDesign | Mac and PC | "Design a voice…": describe it in words and it becomes a reusable voice |
| Qwen3-TTS 1.7B Base | PC | 3-second cloning when Fish isn't available |

Your Voice Lab voices are refused by the HD engines unless they have a consent record.

## 4. Music

* **Reference track.** "Upload a song to sound like…" works with any file, or one from the Learning library.
  VERBATIM analyses it: tempo (spectral-flux autocorrelation), key (Krumhansl profiles), energy, brightness,
  dynamics and vocal share. It fills in BPM, key and style words. The track goes to ACE-Step as reference audio
  ("Match its sound and singing style"), or as a low-strength cover source ("Also follow its groove and
  structure").
* **Better lyrics.** The writer now follows song-craft rules:
  * a title hook that repeats word for word;
  * verse 2 moves the story on;
  * a lifting pre-chorus and a bridge that turns;
  * a syllable range for each section;
  * AABB/ABAB rhyme with open vowels on held notes;
  * no clichés;
  * Devanagari for Hindi.

  Claude drafts, then edits its own draft. Gemma 3 12B is available as a stronger offline writer.
* **Duets.** "Write it as a duet" builds a conversation:
  * he opens, she answers, they meet in the chorus;
  * every duet line is marked (M), (F) or (Both);
  * the marks survive editing in the section cards;
  * the marks reach ACE-Step as [male] / [female] / [male and female together] sub-tags.
* **Downloads.** Downloads from 3.7 are unchanged (MP3, WAV, stems, lyrics).

## 5. Learning library

There are tiles for:
* Voiceovers I like
* Songs I like
* Music styles
* Singing styles
* Lyrics I like
* Sound effects
* My recordings

Each upload is copied, analysed and applied:

| Upload | What it becomes |
|---|---|
| Voiceover | A voiceover style |
| Song, music or singing | Style words weighted ×2 in your taste profile, plus a reference you can pick in Music |
| Lyrics | Style references for the lyric writer ("match the voice, never copy a line") |
| Sound effects | Available to the SFX lane |
| Recording | Offered to Voice Lab with consent |

"Forget" removes the item and its influence. Everything stays on the computer.

## 6. Updates from inside the app

Settings › Updates has two new buttons:

* **"Install an update from a file…"** takes a DMG or Setup.exe and checks it against the SHA256SUMS.txt or
  latest.json beside it.
* **"Publish a new version to GitHub…"** takes a build folder and:
  1. checks every file against SHA256SUMS.txt and latest.json;
  2. creates release v<version>, or reuses it;
  3. uploads what is missing, with progress;
  4. marks it latest.

  It needs a GitHub fine-grained token with Contents: Read and write, kept in the macOS Keychain or Windows
  Credential Manager.

## 7. Build

* The Mac DMG is cross-built on Linux by `packaging/portable/build_mac.py`:
  * python-build-standalone 3.12;
  * wheels for macOS 14+ arm64;
  * Qt for Python 6.9.3, with Multimedia taken from the Addons wheel;
  * the Qt dependency closure checked;
  * universal files thinned to arm64 (each slice keeps its signature);
  * bytecode compiled by the same CPython;
  * an HFS+ image converted to compressed UDIF.
* Bundled models come from `fetch_bundled_models.py`.
* The Windows EXE uses PyInstaller and Inno Setup under Wine.

## 8. What's next (research, December 2026)

| Area | Best next step | Why |
|---|---|---|
| Voice | Make Fish Audio S2 Pro the default on Apple Silicon, with a few designed "house voices" saved once | It leads the open models on the Speech Arena and takes ElevenLabs-v3-style tags. Qwen3-TTS VoiceDesign creates new voices from a description. Neither has been heard on a real Mac yet. |
| Voice, Hindi | Chatterbox Multilingual v3 through mlx-audio for Hindi and Indian languages; keep Supertonic for speed | Qwen3-TTS has no Hindi. Chatterbox is MIT and covers 23 languages, but it is no longer maintained. |
| Music | ACE-Step 1.5 XL (4B, April 2026), plus a LoRA trained on 8–20 Infinite Story songs (about an hour on a 24 GB GPU) for a house sound | The base model has good vocals; a LoRA gives a consistent style. |
| Music, research | YuE2-3B (September 2026, CC BY-NC) on the Cloud GPU for full songs with an editable score | Its paper reports a near tie with Suno v5 in blind tests (experts still prefer Suno v6). It needs 24 GB of NVIDIA memory, so it can't run on a Mac. |
| Instrumentals | Stable Audio 3 Medium for beds and scores | Strong instrumentals; Community licence below USD 1 M revenue |
| Separation | Add Mel-Band RoFormer vocals (MIT, GPU) beside UVR, and the MRX fast mode for long films | Cleaner vocals; MRX is about 50× faster than TIGER |
| Lip-sync | LatentSync 1.6 on the Cloud GPU for final films; keep Wav2Lip locally for checks | Higher quality |
| Product | Sync the Learning library to a shared team folder; A/B "which take is better" voting that feeds the taste profile | Lets the whole team shape the results |
