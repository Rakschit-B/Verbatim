# VERBATIM 3.11 — Delivery styles, passage reading, My sound

Infinite Story LLP · internal · December 2026

## Why voiceovers still sounded robotic
1. **The stock voices.** Kokoro and Supertonic are small, fast models. They can't perform like
   ElevenLabs v3 or Suno, whatever we do to their pauses.
2. **Sentence-by-sentence reading.** VERBATIM sent each sentence to the engine on its own, then glued the
   sentences together. Even a great model sounds like it is reading a list that way, because it never sees
   the next sentence and can't phrase across it.

## What 3.11 changes

### HD voices read whole passages
- With an HD voice (Fish S2 Pro or Qwen3-TTS), consecutive sentences of a paragraph are sent as one passage
  of up to about 280 characters. The model phrases them together: breath, pitch arc and timing run across
  the sentences.
- VERBATIM then finds each sentence's boundary inside the audio, at the quietest point near where the text
  predicts it, so subtitles and per-line timing still work.
- A strong change of emotion (whisper, excited, angry, sad, urgent) starts a new passage.
- The 3.10 phrase splitting and pitch shaping no longer touch HD voices, because the model does that
  better.
- Turn this off with **Read as passages** (Voiceover › Delivery row).

### HD voices first
- The voice list puts HD voices on top and selects one by default when installed.
- Without them, the note under the voice picker says plainly that the stock voices sound read-aloud.

### Delivery styles
A delivery style is about a dozen numbers that describe *how* someone reads, never *who* they are:
- speaking rate (syllables per second),
- pauses: how often, typical length, long length,
- phrase length,
- pitch range and movement in semitones,
- how phrases end (falling or held),
- loudness dynamics.

No audio, voice print or embedding is stored.

When you pick a delivery:
- **HD voices** get an acting note built from the numbers: Qwen3-TTS takes it as an instruction, Fish S2
  Pro as an inline tag such as `[slow, deliberate, dramatic pauses]`.
- **Pauses** between sentences and paragraphs are drawn from the style's own range.
- **Pace** is measured on the first takes and corrected toward the style's rate: a pitch-preserving stretch
  for HD voices, the speed control for stock voices, limited to ±22 %.

Six built-in styles were measured from reference performances. Pace was set by hand where a recording was
too processed (music, compression, effects) to count syllables reliably.

| Style | Pace (syl/s) | Pauses (typical–long, s) | Melody (semitones) |
|---|---|---|---|
| Epic storyteller — Hindi, weighty and dramatic | 3.6 | 0.53–2.2 | 11.1 |
| Regal and commanding — Hindi, cinematic | 4.0 | 0.79–2.0 | 10.3 |
| Wise, warm narrator — slow, resonant, unhurried | 3.9 | 1.0–2.3 | 8.6 |
| Candid conversation — thoughtful interview | 4.6 | 0.42–1.08 | 9.1 |
| Easy-going and relaxed — laid-back interview | 4.4 | 0.45–1.2 | 7.4 |
| Trailer voice — low, gravelly, punchy | 3.3 | 0.7–1.6 | 5.9 |

- **Learn delivery…** measures any recording you have the right to use: your own reads, your team's, or
  licensed ones. It removes music first and counts syllables from a transcript where a transcriber exists
  for the language. Out-of-range values are clamped to real speech and flagged as "estimated".
- **Design a matching voice…** creates an original HD voice (Qwen3-TTS VoiceDesign) from a written
  description that suits the style.
- Delivery styles travel in team-learning packs.

### What we did not do
We do not clone the voices of public figures or anyone else without consent. The reference recordings
shared for this release (public performances by well-known actors) were used only to measure delivery
numbers. No audio from them is stored, shipped or used for synthesis. Voice cloning still needs a consent
record.

## My sound — music in your own style
**Music Studio › My sound › Train my sound…**
- Add 4–10 of your own or your team's songs in one style, describe the style in a few words, and confirm the
  rights.
- VERBATIM copies the songs, measures your **recording style**, and writes down the lyrics of vocal songs.
  It then fine-tunes ACE-Step 1.5 on them as a LoRA: a small add-on that learns the singing, grooves, guitar
  and drum sounds and arrangement habits.
- A trigger word is added to each caption, and **strength** (30–120 %) sets how hard the sound steers the
  song.
- Training uses ACE-Step's Side-Step trainer (`train.py fixed`, preprocess then train).
- Time: ACE-Step's guide quotes about an hour for 8 songs on a 12 GB NVIDIA GPU. A Mac GPU takes several
  hours, and the Cloud GPU is the quick route. The dialog shows an estimate. Training runs as a job and
  notifies you when done.
- **Master like our recordings** works immediately, without training. It EQ-matches each take to the average
  1/3-octave balance of your songs (smooth, linear phase, at most ±8 dB), then matches their stereo width
  and loudness.

## Tests
142 automated tests pass, including the passage-grouping and boundary tests, style pauses and pace
correction, delivery learning with clamping, recording-style matching, the LoRA request mapping, and the
trainer's two-step command line.

## Known limits
- **Passage reading and acting notes** need the HD voices installed (Settings › HD voices, or Voiceover ›
  Get HD voices).
- **LoRA training was not run end-to-end here.** The build machine has no GPU and can't download the music
  model. The command lines and file layout follow ACE-Step's trainer, and the first real run happens on
  your Mac or the Cloud GPU.
- **Syllable rates in delivery styles** are estimates. They are accurate enough to steer pace, not to be
  quoted.
