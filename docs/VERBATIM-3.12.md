# VERBATIM 3.12 — Voice quality, storage, team access, Fish server, personal models, Video Maker

Infinite Story LLP · internal · December 2026

Built from features of the first 7 of 19 open-source repos: voicebox (MIT), VoiceStudio (AGPL — ideas
only, no code), fish-speech, GPT-SoVITS (MIT), Real-Time-Voice-Cloning (MIT), Coqui TTS (MPL-2.0) and
MoneyPrinterTurbo (MIT). Attributions are in THIRD_PARTY_NOTICES.md.

## Storage & clean-up
- New **Storage** page: everything VERBATIM keeps, grouped into Work, Library, Cache and Engines & models.
  Sizes, dates, and which voices are actually used.
- Suggestions: work older than N days, voices not used in any voiceover.
- Deleting moves items to the Trash, unless you choose permanent. Anything a running job uses is refused.
- Library rows have a delete button.

## Better voice learning
- Each recording is cleaned (DC, silence trim, level), and the best 6–15 s window is picked automatically.
- A quality score per sample, with the issues spelled out: clipping, noise, room echo, music, length.
- A voice can hold **several samples**. The reference is rebuilt from the best ones.
- **Record a sample**: read a prompt into the microphone, so the transcript is exactly right.
- Every take is checked after it is spoken: word error rate (it re-transcribes), voice similarity
  (CAM++ speaker embedding), runaway audio and clipping. A bad take is redone once with a new seed.
- **Lock seed** keeps a voice consistent across sessions.
- **Compare engines** plays the same line on every installed engine.
- **Compare voices** (Voice Studio › Characters) warns when two characters sound too alike for a dialogue.

## New voice engines
- **VoxCPM2** (Apache-2.0): clones voices, including Hindi; commercial use is allowed.
- **Fish Audio server** (Settings): point VERBATIM at a Fish server running Fish Audio's newest model.
  Licence confirmed by Rakschit on 29 Dec 2026 (revenue under USD 50k, internal use). Multi-speaker
  dialogue is sent as one scene, so the voices react to each other.
- Fish S2-Pro (local) remains **research licence — not for client work**.
- **Personal models** (GPT-SoVITS v2): train a model on 45 s or more of one consented voice. Clips are
  prepared and transcribed, you check the transcripts (outlier rate flags show wrong ones), then train.
- Text tags in scripts: `[pause]`, `[pause 500ms]`, `[slow]…[/slow]`, `[fast]`, `[emphasis]`, `[spell]`,
  `[[word|reading]]`.
- Audiobook export: M4B with chapters.

## Video Maker (new page)
Topic or script in, finished video out:
- The script is written offline (Gemma) or by Claude, or you paste your own.
- Shots come from our footage folder and/or Pexels and Pixabay stock (free keys, kept in the keychain).
- Voiceover in any VERBATIM voice and delivery; composed music, our own music, or none.
- Burned-in subtitles; 9:16, 16:9, 1:1 or 4:5; crop or letterbox; cuts or dips; several versions per run.
- Stock clips are cached and show up under Storage.

## Team access
- Built: request → approve by Rakschit's VERBATIM → device-bound signed grant; admin view of who is signed
  in and from where; codes for offline approval; optional Microsoft sign-in.
- **Not switched on yet.** Until the admin key and relay are set up (January 2027, with the team), the app
  stays open, as before.

## Skipped on purpose
- Coqui XTTS-v2 weights: CPML licence, non-commercial.
- Real-Time-Voice-Cloning models: outdated (its own README says so). Its ideas (record in the app, voice
  map) are in.
- No voices of real people are cloned without consent.

## Not tested on real hardware here
VoxCPM2, personal-model training and the Fish server were tested with mocks only; the first real run on a
Mac downloads the models.
