# VERBATIM 3.10 — HD lip-sync, best-quality stems, section export, team learning, natural delivery

Infinite Story LLP · internal · December 2026

## Tasks that finish while you're elsewhere
Every task (extraction, transcription, voiceover, music, localisation) keeps running when you switch pages.
When one finishes, a card appears in the corner of the window with **Open** (jumps to the page with the
result) and **Show in folder**. If VERBATIM is in the background, it also shows a system notification
(macOS Notification Centre / Windows Action Center) and the Dock icon bounces (taskbar flash on Windows).
A task that stops with an error shows a warning card with the reason.

## Video Localise — HD lip-sync (default)
This uses the open-source pipeline behind most recent dubbed-meme clips (FaceFusion's lip-sync processor):

1. Find the face and five landmarks on every frame (YOLO-face), smoothed across frames.
2. Align the face to the 512-px FFHQ template.
3. EDTalk (256 px) redraws the mouth from the new voice, using 80-band audio frames.
4. GFPGAN 1.4 restores the face detail.
5. Blend only the lower face back in, with colour matching, through the inverse transform.

Modes:
- **HD** is the default (about 610 MB downloaded once).
- **Fast** uses the 3.6 Wav2Lip-style path.
- **Cloud** uses LatentSync on a rented GPU, for long films.

For HD, your own cloned voices go through Fish S2 Pro on a Mac with MLX ready.

Speed: HD redraws every frame with a face. It ran at about 0.16 fps on a 2-core build machine; Apple Silicon
with CoreML is considerably faster. Use Fast for drafts and Cloud for features.

## Extract Audio — better separation
- **Best-quality vocals — Mel-Band RoFormer.** The vocals model behind most current open-source separation
  results; the instrumental is the mix minus the vocals.
- **Four stems — SCNet:** drums, bass, other instruments, vocals.
- **Dialogue / music / effects (TIGER-DnR)** now also cleans music beds in Video Localise and Feature Film
  before falling back to UVR.
- Models download from Hugging Face on first use and are checked with sha256.

## Select a section and export
A waveform editor: drag to select, nudge start and end to the millisecond, play the section, then export it
as WAV, MP3 or MP4 (re-encoded so the cut is frame-accurate). It's available in three places:
- **Extract Audio › Select a section…** (extract only that part),
- **Transcribe › row menu › Select a section & export…**,
- **Transcript editor › Export section…** (pre-selects the chosen lines).

## Team learning (admin)
- **Everyone: Learning › Share my learning…** saves a `.verbatimlearn` pack to a team folder (OneDrive,
  SharePoint, any shared drive). The pack holds the Learning library, characters, voiceover styles,
  pronunciations and music taste. Cloned voices are included only if ticked, and only those with a consent
  record.
- **Admin: Learning › Admin…** is a Microsoft sign-in with a device code, approved in Microsoft
  Authenticator. Only **rakschit@infinitestory.in** and **rakschit@gmail.com** are accepted; any other
  account is refused. The admin session lasts 8 hours. From there you can:
  - collect every pack in the team folder (or add packs by hand),
  - **Download team learning** (one merged pack: duplicates removed, characters and pronunciations combined,
    taste history joined),
  - **Apply to this computer**.
- **Next build:** put the merged pack at `assets/learning/team.verbatimlearn`. Every install of that version
  applies it once on first start, so the whole office starts from everyone's learning.

One-time admin setup:
1. Go to portal.azure.com › Microsoft Entra ID › App registrations › New registration.
2. Name it "VERBATIM Admin" and choose "Accounts in any organizational directory and personal Microsoft
   accounts".
3. Under Authentication, set "Allow public client flows" to Yes.
4. Paste the Application (client) ID into VERBATIM the first time you open Admin. It's stored only on that
   computer.

## Natural delivery (Voiceover, Dialogue, Voice Studio)
- **Phrasing:** each line is split at sentence ends, ellipses, dashes, semicolons and colons. Abbreviations,
  decimals and times ("Mr.", "5.30 p.m.") are not treated as breaks.
- **Pauses** fit each kind of break: an ellipsis hangs, a dash is brief. They are longer for calm, sad or
  whispered lines and shorter for excited ones, with a little human irregularity.
- **Intonation:**
  - the opening phrase sits a touch higher,
  - a question lifts at its end,
  - an exclamation gets a little lift,
  - the last phrase settles lower,
  - phrase tails relax in loudness.
- **Pace** varies slightly within a line: steady opening, quicker middle, slower close.
- **Breaths:** a soft in-breath before longer pauses (optional).
- **Controls:** the Natural delivery slider (0–100 %, default 70) and the Breaths toggle. Timed dubs use a
  gentler 35 % with no breaths, so lines still fit their slots. ElevenLabs v3 voices are left alone, since
  they perform this themselves.
- **More voices:** all 51 Kokoro v1.0 speakers, up from 20. English US/UK, Hindi, Mandarin, Japanese,
  Spanish, French, Italian and Portuguese all gain voices.

## Music — human feel
On by default. It asks ACE-Step for an expressive human vocal with natural phrasing and breaths and a dynamic
rise and fall, or for real-musician dynamics on instrumentals.

## Fixes
- Sidebar progress rows no longer leave a ghost row over the menu after a task ends. Every list that is
  rebuilt now hides old rows before deleting them.

## Not done, on purpose
- Suno and ElevenLabs are not reverse-engineered. We learn from their public features and from open-source
  research only.
- Voice cloning still needs a consent record.
