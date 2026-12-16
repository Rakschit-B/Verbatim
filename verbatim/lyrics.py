# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Song sheets: sections, lyrics and who sings each part (male / female / duet / chorus), plus the lyric
writer — offline (Gemma 3 on this computer, via llama.cpp) or online (Claude)."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

SECTIONS = ["Intro", "Verse", "Pre-Chorus", "Chorus", "Post-Chorus", "Bridge", "Hook", "Rap", "Breakdown",
            "Instrumental", "Outro"]
SINGERS = {          # key: (label, ACE-Step caption words, voices layered when casting)
    "male": ("Male", "male lead vocal", 1),
    "female": ("Female", "female lead vocal", 1),
    "duet": ("Duet (male + female)", "male and female duet vocals in harmony", 2),
    "chorus3": ("Chorus · 3 singers", "small group of three singers in harmony", 3),
    "chorus6": ("Chorus · 6 singers", "group chorus of six singers", 6),
    "choir": ("Choir · 12+", "big choir, gang vocals", 12),
    "none": ("Instrumental", "instrumental", 0),
}
WRITER_MODEL = "gemma-3-4b"


@dataclass
class Part:
    section: str = "Verse"
    singer: str = "male"
    lines: list = field(default_factory=list)
    voices: list = field(default_factory=list)   # 3.8 duets: per line "m" | "f" | "b" (both); [] = the part's singer

    def voice_of(self, i: int) -> str:
        return self.voices[i] if i < len(self.voices) and self.voices[i] else ""


MARK = {"m": "(M)", "f": "(F)", "b": "(Both)"}
_MARK_RE = re.compile(r"^\s*(?:\((m|male|f|female|both|all|b)\)|(m|f|male|female|both)\s*[:：])\s*", re.I)


def split_mark(line: str) -> tuple[str, str]:
    """'(F) line' / 'Male: line' → ('f', 'line')."""
    m = _MARK_RE.match(line)
    if not m:
        return "", line
    w = (m.group(1) or m.group(2) or "").lower()
    return {"m": "m", "male": "m", "f": "f", "female": "f", "both": "b", "all": "b", "b": "b"}[w], line[m.end():]


@dataclass
class Sheet:
    title: str = ""
    language: str = "en"
    parts: list = field(default_factory=list)

    def to_ace(self) -> str:
        """Lyrics in ACE-Step's tagged format, with the singer named in each section tag."""
        out, n = [], {}
        for p in self.parts:
            n[p.section] = n.get(p.section, 0) + 1
            num = f" {n[p.section]}" if p.section in ("Verse", "Pre-Chorus", "Bridge", "Rap") else ""
            who = SINGERS.get(p.singer, SINGERS["male"])[0].split(" ·")[0].split(" (")[0].lower()
            tag = f"[{p.section}{num}]" if p.singer == "none" else f"[{p.section}{num} - {who}]"
            out.append(tag)
            last = ""
            for i, ln in enumerate(p.lines):
                if not ln.strip():
                    continue
                vo = p.voice_of(i)
                if vo and p.singer == "duet" and vo != last:   # call and response inside a duet section
                    out.append({"m": "[male]", "f": "[female]", "b": "[male and female together]"}[vo])
                    last = vo
                out.append(ln)
            out.append("")
        return "\n".join(out).strip()

    def casting_caption(self) -> str:
        used = []
        for p in self.parts:
            if p.lines and p.singer not in used and p.singer != "none":
                used.append(p.singer)
        words = [SINGERS[s][1] for s in used]
        if not words:
            return "instrumental"
        if len(words) == 1:
            return words[0]
        return ", ".join(words[:-1]) + " and " + words[-1]

    def to_text(self) -> str:
        return "\n\n".join(f"[{p.section} | {SINGERS.get(p.singer, SINGERS['male'])[0]}]\n" +
                             "\n".join((MARK[p.voice_of(i)] + " " if p.voice_of(i) else "") + ln
                                       for i, ln in enumerate(p.lines))
                             for p in self.parts)

    def as_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "Sheet":
        return Sheet(d.get("title", ""), d.get("language", "en"),
                     [Part(**{k: v for k, v in x.items() if k in Part.__dataclass_fields__}) for x in d.get("parts", [])])


_SINGER_WORDS = [("choir", "choir"), ("chorus 6", "chorus6"), ("six", "chorus6"), ("chorus 3", "chorus3"),
                 ("three", "chorus3"), ("group", "chorus6"), ("chorus", "chorus3"), ("duet", "duet"),
                 ("both", "duet"), ("female", "female"), ("woman", "female"), ("girl", "female"), ("male", "male"),
                 ("man", "male"), ("boy", "male"), ("instrumental", "none")]


def _singer(text: str, default: str) -> str:
    t = text.lower()
    for w, k in _SINGER_WORDS:
        if w in t:
            return k
    return default


def parse(text: str, default_singer: str = "male") -> list[Part]:
    """'[Chorus | Duet]' / '[Verse 1 - female]' / '[Bridge]' headers + lines → parts."""
    parts: list[Part] = []
    cur = None
    for raw in text.splitlines():
        line = raw.strip().strip("*").strip()
        m = re.match(r"^\[(.+?)\]$|^#+\s*(.+)$|^\(?(intro|verse|pre-chorus|chorus|bridge|hook|outro|rap)\b.*\)?:?$",
                     line, re.I)
        if m:
            head = (m.group(1) or m.group(2) or line).strip()
            name = re.split(r"[|\-–:(]", head)[0].strip()
            name = re.sub(r"\s*\d+$", "", name).strip().title().replace("Pre-chorus", "Pre-Chorus")
            if name.lower() not in [s.lower() for s in SECTIONS]:
                name = "Chorus" if "chorus" in name.lower() else "Verse"
            rest = head[len(re.split(r"[|\-–:(]", head)[0]):]
            sing = _singer(rest, "female" if name == "Bridge" and default_singer == "male" else default_singer)
            if name == "Chorus" and not rest.strip():
                sing = "duet"
            cur = Part(name, sing, [])
            parts.append(cur)
            continue
        if not line:
            continue
        if cur is None:
            cur = Part("Verse", default_singer, [])
            parts.append(cur)
        mark, line = split_mark(line)
        if mark or cur.voices:
            cur.voices += [""] * (len(cur.lines) - len(cur.voices)) + [mark]
        if line.strip():
            cur.lines.append(line.strip())
        elif mark:
            cur.voices.pop()
    for p in parts:   # a section whose lines alternate singers is a duet
        if len({v for v in p.voices if v}) > 1 and p.singer in ("male", "female"):
            p.singer = "duet"
    return parts


def duet_plan() -> list[tuple[str, str]]:
    """A conversation: he opens, she answers, they meet in the chorus, trade lines in the bridge."""
    return [("Intro", "none"), ("Verse", "male"), ("Verse", "female"), ("Pre-Chorus", "duet"), ("Chorus", "duet"),
            ("Verse", "female"), ("Verse", "male"), ("Chorus", "duet"), ("Bridge", "duet"), ("Chorus", "chorus6"),
            ("Outro", "duet")]


def default_plan() -> list[tuple[str, str]]:
    return [("Intro", "none"), ("Verse", "male"), ("Pre-Chorus", "female"), ("Chorus", "duet"),
            ("Verse", "female"), ("Chorus", "chorus3"), ("Bridge", "male"), ("Chorus", "choir"), ("Outro", "duet")]


SYLLABLES = {"Intro": "4–8", "Verse": "7–10", "Pre-Chorus": "6–9", "Chorus": "5–8", "Post-Chorus": "3–6",
             "Bridge": "6–9", "Hook": "3–6", "Rap": "10–14", "Breakdown": "3–6", "Outro": "4–8"}


def _prompt(brief: str, language: str, plan: list[tuple[str, str]], mood: str, references: list[str] | None = None,
            duet: bool = False) -> str:
    from .translate import LANG_NAMES

    lang = LANG_NAMES.get(language, language)
    plan_txt = "\n".join(f"[{s} | {SINGERS[g][0]}]  ({SYLLABLES.get(s, '6–9')} syllables a line)" for s, g in plan)
    script = {"hi": "Write Hindi in Devanagari, everyday spoken Hindi/Hindustani, a few English words only where "
                    "natural. ", "pa": "Write Punjabi in Gurmukhi. ", "ur": "Write Urdu in Nastaliq script. "}.get(
        language, "")
    has_duet = duet or any(g == "duet" for _, g in plan)
    duet_rules = ("\nDUET: this is a conversation between a man and a woman — two points of view on the same story. "
                  "In every [... | Duet …] section start EACH line with (M), (F) or (Both): trade lines or couplets "
                  "(call and response), let one answer or contradict the other, and sing the hook line together "
                  "as (Both). Solo sections are that singer's own perspective (he says 'I'/'you' to her and vice "
                  "versa).") if has_duet else ""
    refs = ""
    if references:
        refs = ("\nSTYLE REFERENCES the client loves — match their voice, rhythm and imagery, but never copy a line "
                "or phrase:\n" + "\n---\n".join(r.strip()[:900] for r in references[:3]))
    return (f"You are writing an original, release-ready song in {lang}.\n{script}"
            f"BRIEF: {brief}\nSOUND / MOOD: {mood or 'as the brief suggests'}\n"
            "CRAFT RULES:\n"
            "• The chorus is the song's title idea in one short, singable hook line — it opens or closes the "
            "chorus and repeats word for word every time the chorus returns.\n"
            "• Verses tell the story with concrete, specific pictures (places, objects, small moments) — show, don't "
            "tell; verse 2 moves the story forward, never repeats verse 1.\n"
            "• The pre-chorus lifts: shorter lines, rising tension, ends on a word that launches the chorus.\n"
            "• The bridge changes the angle (a twist, a memory, a promise).\n"
            "• Keep every line within its syllable range so it sits on the beat; end rhymes AABB or ABAB, plus "
            "internal rhyme and open vowels on long held notes (aa, oh, ay).\n"
            "• No clichés (fire/desire, heart/apart, dil/manzil filler), no brand or artist names, no stage "
            "directions." + duet_rules + refs +
            "\nKeep this exact section order and the singer named in each header. Write 2–4 lines per section "
            "(Intro/Outro 0–2). Output ONLY the headers and lyrics, nothing else:\n\n" + plan_txt)


def _polish_prompt(text: str, lang: str) -> str:
    return ("You are a hit songwriter editing a draft. Make it better without changing its structure, headers or "
            "(M)/(F)/(Both) markers: sharpen the hook so it is instantly memorable, fix any line that does not "
            "scan, replace every cliché with a fresh concrete image, strengthen the rhymes, make the duet lines "
            f"answer each other. Keep the language ({lang}). Output ONLY the improved lyrics with the same "
            "headers.\n\nDRAFT:\n" + text)


def write(brief: str, language: str = "en", plan: list[tuple[str, str]] | None = None, mood: str = "",
          engine: str = "offline", progress=None, seed: int = -1, duet: bool = False,
          references: list[str] | None = None, polish: bool = True) -> list[Part]:
    """engine: 'offline' (Gemma 3 4B), 'offline-12b' (Gemma 3 12B) or 'claude'. Claude drafts, then edits its draft."""
    from .translate import LANG_NAMES

    plan = plan or (duet_plan() if duet else default_plan())
    if references is None:
        try:
            from .learning import lyric_references

            references = lyric_references(language)
        except Exception:
            references = []
    prompt = _prompt(brief, language, plan, mood, references, duet)
    say = progress or (lambda f, m: None)
    system = ("You are an award-winning lyricist for Indian and international pop, film and advertising music. "
              "You write original lyrics only.")
    if engine == "claude":
        from .translate import ClaudeTranslator

        say(0.2, "Claude is writing the lyrics…")
        cl = ClaudeTranslator()
        text = cl._call(system, prompt, temperature=0.9)
        if polish:
            say(0.6, "Claude is polishing the hook and the rhymes…")
            try:
                better = cl._call(system, _polish_prompt(text, LANG_NAMES.get(language, language)), temperature=0.6)
                if len(parse(better)) >= max(1, len(parse(text)) - 1):
                    text = better
            except Exception:
                pass
    else:
        from . import llm

        name = "gemma-3-12b" if engine == "offline-12b" else WRITER_MODEL
        say(0.05, "Preparing the offline lyric writer (one-time download)…")
        server = llm.ensure_server(say)
        model = llm.ensure_model(name, say)
        say(0.5, "Writing lyrics on this computer…")
        with llm.LlamaServer(model, server, ctx=6144) as srv:
            text = srv.complete(f"<start_of_turn>user\n{system}\n\n{prompt}<end_of_turn>\n<start_of_turn>model\n",
                                n_predict=1100, temperature=0.85, seed=seed)
    parts = parse(text)
    # keep the user's singer plan even if the model drifted
    for p, (s, g) in zip(parts, plan):
        if not (g == "duet" and p.singer == "duet"):
            p.singer = g
    say(1.0, "Lyrics ready.")
    return parts
