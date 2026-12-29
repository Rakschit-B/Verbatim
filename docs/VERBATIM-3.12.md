# VERBATIM 3.12 (in progress) — repos 1–2 of 8: Voicebox, VoiceStudio

Infinite Story LLP · internal · December 2026 · not built yet; the build comes after all 8 repos

## Where the features come from
| Repo | Licence | How it's used |
|---|---|---|
| Voicebox (jamiepine/voicebox) | MIT | Ideas and the approach for reference cleaning, run-on detection and output trimming, reimplemented with attribution (THIRD_PARTY_NOTICES.md). Also its engine choice (VoxCPM-class cloning) and the audiobook export idea. |
| VoiceStudio (debpalash/VoiceStudio) | AGPL-3.0 | **Ideas only, no code.** Copying AGPL code into VERBATIM would require publishing VERBATIM's source under the AGPL. Taken as ideas: speech review with automatic retakes, inline pause/speed/spell tags, the storage and clean-up screen, VoxCPM2 as an engine. |

## Infinite Story sign-in
- **Every start checks your account.** Sign in with Microsoft using a device code. Microsoft runs the
  password and second step (Authenticator, SMS or email one-time code, as the account is set up).
- **Who is accepted:** any `@infinitestory.in` account, only from the Infinite Story Microsoft 365 tenant
  once the tenant ID is set, plus `rakschit@gmail.com`.
- **Staying signed in:** VERBATIM remembers you. On each start, and every 6 hours, it quietly re-checks with
  Microsoft using the refresh token kept in the system keychain. A disabled account loses access. Offline,
  access lasts up to 14 days.
- **Settings › Account** shows who is signed in and has **Sign out**.
- **Before building:** fill in `assets/auth.json` with the Entra app's client ID (public client flows on) and
  Infinite Story's tenant ID.
- **Limits:** this is a gate in the app, not copy protection. Keep the installers and the GitHub repo
  private.
- **Why not our own email OTP:** VERBATIM has no server to send codes from. Putting mail credentials inside
  the app would let anyone who opens it extract them. Microsoft's sign-in already includes email codes and
  MFA.

## Storage & clean-up (new page, sidebar › Storage)
- **What it lists**, each with its size, last change and what uses it:
  - **Work:** voiceovers, songs, extracted audio, live calls, films, transcript projects.
  - **Library:** learned voices, designed voices, trained sounds, Learning references.
  - **Cache:** re-take caches, temporary files.
  - **Engines & models:** runtimes and models (downloaded again when next needed).
- **Quick selections:** *Select old work* (older than N days and unused), *Select unused voices*, *Select
  caches*.
- **Deleting** moves items to the Trash by default, or deletes permanently if you choose. Library entries are
  removed through their own lists, so a deleted voice disappears everywhere.
- **Protection:** items used by a running task can't be deleted, and voices in use by characters or
  voiceovers are flagged before deletion.
- **Library page:** each creation has a delete button (to the Trash), and there's a **Storage & clean-up…**
  shortcut.

## Better voice learning
- **Reference cleaning:** DC offset removed, silence trimmed, peaks capped, quiet recordings boosted.
  VERBATIM then picks the cleanest 6–15 s, cut at quiet points.
- **Quality score (0–100) with plain advice:** too short or long, clipping, background noise, echo, music
  underneath.
- **Voice profiles with several samples:** each recording becomes a scored sample with its transcript.
  - You can edit the transcript; engines align the voice to it, so wrong text hurts.
  - Untick weak samples; the ticked ones are joined, best first, up to 24 s, into the reference.
  - Older voices are converted automatically.
- **Improve voice…** on a learned character opens the profile: samples, transcripts, quality, add
  recordings, choose the cloning engine, **Lock this voice** (fixed seed), and **Compare engines**, which
  reads a test line with every installed engine so you keep the one that sounds most like the person.
- **VoxCPM2 engine (Apache-2.0):**
  - 48 kHz cloning and voice design in 30 languages, including Hindi.
  - Runs on Mac (MPS) and Windows, so Hindi cloning finally works on PCs too.
  - Delivery styles and emotions become VoxCPM2's style control.
- **Review and retake:**
  - Every cloned or designed take is trimmed of run-on noise after the line ends.
  - It's checked for running on, missing or wrong words (a transcript comparison for English and 24
    European languages), clipping, and drifting away from the voice (speaker similarity against the
    reference, CAM++ model, bundled).
  - If something is wrong it is retaken once with a new seed, and the better take is kept.
- **Long text** is read in sentence-group chunks joined at quiet points with a short crossfade.

## Inline performance tags (every engine)
`[pause]`, `[pause 500ms]`, `[pause 1.5s]` · `[slow]…[/slow]`, `[fast]…[/fast]`, `[emphasis]…[/emphasis]` ·
`[spell]GPU[/spell]` · `[[VERBATIM|ver-bay-tim]]` (one-off pronunciation).
`[laugh]`, `[sigh]`, `[breath]` and similar are kept for Fish S2 Pro and removed for engines that would read
them aloud. Subtitles never show the tags.

## Audiobook export
Voiceovers with three or more paragraphs also come as an M4B with a chapter per paragraph. It appears among
the downloads as "Audiobook (M4B, chapters)".

## Tests
159 automated tests pass (17 new). The new ones cover:
- quality scoring (noise, short, clipping), window picking, run-on detection and trimming,
- word error rate and the retake decision, speaker similarity on real speech,
- multi-sample profiles,
- tags in a full voiceover (pauses, slow speed, clean subtitles), M4B chapters,
- storage scan and delete (running-task protection, voice usage, safe Library targets),
- the sign-in allow-list, tenant check and 14-day expiry,
- the new pages.

## Not yet tested on real hardware
VoxCPM2 was not run (the build machine cannot download Hugging Face models). Microsoft sign-in needs the
Entra app and tenant IDs before it can be tried end to end.

---

# Repos 3–4: fish-speech, GPT-SoVITS — and team access by approval

## Team access by approval (replaces the Microsoft IDs as the main route)
1. On a new computer the person types their **name and Infinite Story email** and presses **Request
   access**. VERBATIM creates a device key, kept in the system keychain, and sends the request to the
   access relay.
2. On Rakschit's computer, which is the only one holding the **admin key**, VERBATIM shows a notification.
   **Settings › Team access** lists who asked, which computer and system, when, and from where (city,
   region, country from the internet connection). The buttons are Approve and Deny.
3. Approve signs an access grant with the admin key. The person's VERBATIM picks it up within about 5
   seconds, checks the signature against the admin public key built into the app, and opens.
4. **People & computers** lists everyone with access: app version, last seen, last location, and the last
   30 check-ins. **Revoke** locks a computer at its next check-in (start, or within 6 hours).
5. Offline: access keeps working for 30 days after the last successful check-in.
6. **No relay, or offline:** the same works by copy-paste. The person sends a request code over WhatsApp,
   Teams or email, Rakschit pastes it into **Approve a code**, and sends back the approval code.
7. The **access relay** is a free Cloudflare Worker (`cloud/access-relay`, about 10 minutes to set up). It
   stores requests and check-ins and cannot approve anyone. It was tested end to end with the real worker
   code: request, approve, check-in with location, revoke, a forged grant refused, and a non-admin refused.
8. **Privacy notice:** the request screen tells people that their name, email, computer name and system,
   and approximate city are shared with the admin.
9. **Limits:** the typed email isn't proven. Rakschit decides, seeing the computer and the location.
   Microsoft sign-in stays available as an option if an Entra app is ever configured.

**Before the build:** create the admin key on Rakschit's computer (Settings › Team access › Admin key; it
generates there and never leaves), deploy the relay, then put the relay URL and admin public key into
`assets/access.json`.

## Fish Audio (fish-speech repo)
- **Fish Audio server engine:** Drama 3 (or S2-Pro) running on an NVIDIA machine, either an office PC or a
  Cloud GPU. Set it in Settings › Fish Audio server (address and API key; the key goes in the keychain).
  - Clones learned voices using their best samples and transcripts as references.
  - Keeps inline tags ([whisper], [laughing] and so on).
  - **One-pass dialogue scenes:** Dialogue scripts with up to 3 characters per passage are voiced in one
    performance using `<|speaker:N|>` tags. The turns are then split back into lines for timing and
    subtitles.
- **Licences (important):**
  - Drama 3 and the fish-speech code are under the **Fish Audio Community License**: commercial use only
    while the annual revenue of Infinite Story and its affiliates is under **USD 500,000**. Delivering
    finished audio to clients is allowed; giving clients self-serve access is not.
  - **S2-Pro weights are research / non-commercial only.** This includes the Fish S2 Pro engine VERBATIM
    already uses on Macs, which is now labelled "not for client work".
  - The Fish server engine stays off until the licence box in Settings is ticked.
- **Drama 3 needs an NVIDIA GPU.** It does not run on Macs.

## Personal voice models (GPT-SoVITS, MIT)
- **What it is:** Voice profile › **Personal model** trains a learned voice on 1–10 minutes of its own
  recordings instead of a 20-second sample. That gives a closer timbre and the person's own rhythm and
  pronunciation. Steps:
  1. **Prepare training clips** cuts the recordings at pauses into 3–12 s clips (removing music when
     present) and transcribes them.
  2. **Check transcripts** lets you fix words or drop clips.
  3. **Train** runs the official GPT-SoVITS steps: text, HuBERT, semantic, SoVITS, then GPT.
- **After training**, the voice's engine is set to "Personal model" and every voiceover uses it.
- **Languages:** English, Chinese, Japanese, Korean, Cantonese. There is no Hindi; use VoxCPM2 for Hindi.
- **Training time:** about 10–25 minutes on an NVIDIA GPU. On a Mac it runs on the processor (the
  GPT-SoVITS authors found Mac-GPU training lowers quality), roughly 1–2 hours.
- **Downloads, first time only:** about 1.6 GB of trainer and about 1.3 GB of base models.
- **Not run here:** the build machine has no GPU and no Hugging Face access. The orchestration is tested
  with stand-ins: step order, configs, file merges, weight pickup and routing.

## Tests
167 automated tests pass (8 new). The new ones cover:
- grants, codes and forgery checks,
- the relay end to end under Node,
- the 30-day offline window,
- the request and admin screens,
- the Fish server (references, auth, scene tags, licence gate) against a local mock server,
- one-pass dialogue scenes,
- personal-model dataset, training request and routing,
- the GPT-SoVITS training pipeline order.
