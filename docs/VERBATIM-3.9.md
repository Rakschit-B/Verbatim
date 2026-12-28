# VERBATIM 3.9 — Live Call, Voiceover Studio, resizable Transcribe

© 2026 Infinite Story LLP — internal build.

## Fixed: Voiceover / Voice Studio "freeze"

The 3.8 Mac log showed `KeyError: 'mlx'` 25 times, each time from `hdvoice.engine_available()` while the Voiceover
page loaded. The HD-voice table named the Mac engine "mac" while the code asked for "mlx". The error stopped the
page switch, so the app stayed on Transcribe, still showing Transcribe's Queue / Transcripts tabs, and looked
frozen.

- The table now uses the right name, and a test runs the Mac code path.
- `Window.go()` now switches page first and then refreshes it. A failing refresh is logged and reported in the
  status line, but never leaves you stuck on the old page (also tested).

## Live Call (new page)

It records the microphone ("You") and the computer's sound ("Call"), from Teams, Zoom, Meet, WhatsApp, a browser or
anything else, into a stereo WAV.

**How the computer's sound is captured**

| System | Method |
|---|---|
| macOS 13+ | ScreenCaptureKit, audio only. VERBATIM's own sound is excluded. macOS asks once for Screen & System Audio Recording permission. |
| Windows | WASAPI loopback of the default speakers (PyAudioWPatch) |
| Either | Any loopback device, e.g. BlackHole |

**Three passes, as Teams does it**

1. **Captions.** Each phrase ends on 0.6 s of silence (or after 12 s), is transcribed on this computer (Parakeet;
   Whisper turbo for other languages), and is attributed You or Call by comparing the two channels.
2. **Rolling re-check.** Every three phrases, the last 40 s are decoded again in one piece. Phrases whose words
   change are replaced and underlined, and hovering one shows what it said first.
3. **Final.** When you stop, the whole recording goes through the full Transcribe pipeline (engine, VAD,
   vocabulary, speakers). The page lists every word that changed from the live captions before you download the
   Word / text / subtitle files.

A "Names and terms in this call" field feeds the vocabulary, the same idea as Teams using meeting names and
attachments. The page reminds you to tell everyone the call is being recorded. Everything is kept under
`<output>/Live Calls/<date time title>/`.

## Transcribe: resizable and smaller

- Drag the divider between the drop area and the files list; the files list follows.
- Drag the divider before the right panel (Settings / Speakers / Vocabulary / Output) to resize it, between
  300 and 640 px.
- Both positions are remembered.
- The chapter tabs (Queue, Transcripts, Projects…) and the right panel's tabs, labels and fields use smaller type
  and padding.

## Voiceover Studio (own tabs)

Voiceover no longer shows Transcribe's tabs. It has its own:

| Tab | What it does |
|---|---|
| Create | The 3.8 creator with lanes (voice / music / beats / SFX). New: characters at the top of the voice list, **audio tags** (start a sentence with [whisper] [excited] [sad] [calm] [serious] [urgent] [warm], as in ElevenLabs v3), and a **pronunciation dictionary** (DDL → D D L). |
| Dialogue | Write it like a play (`Riya: …` / `Arjun: …`). Every speaker gets a voice, and "Auto-cast ♀ ♂" alternates female and male. Music, beats and SFX lanes are available, and "Open its lanes in Create" opens the result in the mixer. Modelled on ElevenLabs' Text to Dialogue. |
| Characters | Reusable voices with a personality. A new character asks: name, male/female, age, country / accent style, tone, language and voice, or "Design a new HD voice from these answers" (Qwen3-TTS VoiceDesign). You can play a sample, use it, edit it or delete it. Modelled on ElevenLabs' Voice Library and Suno's Voices/Personas. |
| Learn a voice | Upload one or more recordings and answer the same questions. Then confirm permission: your own voice is recorded as a self-declaration; anyone else's needs a signed form. VERBATIM builds the voice in Voice Lab (music removed automatically, extra recordings kept for range) and saves it as a character. There's also a link to learn a delivery style instead. |
| Coming next | Voice changer, long-form studio, dubbing editor, text-to-SFX, voice remix, professional clone, live voice and team voice library |

## What the research changed

- **ElevenLabs (2026):**
  - v3 audio tags and Text to Dialogue led to the tags and the Dialogue tab;
  - Voice Design and Remix (v4, December 2026) led to character → voice design;
  - pronunciation dictionaries led to Pronunciations.
- **Suno (v5.5 / v6, Studio 2.x):**
  - Voices and Personas led to Characters;
  - My Taste is already in the taste profile and Learning;
  - Studio lanes and stems are already in the Voiceover lanes and Extract Audio.
- **Microsoft Teams live transcription:** captions with speaker attribution, meeting context for jargon, and a
  transcript you review afterwards led to Live Call's three passes.
