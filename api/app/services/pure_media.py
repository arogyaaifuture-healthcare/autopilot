"""Pure media logic (no network, no DB, no subprocess): text chunking, caption timing, ASS subtitles, sizes."""
import re

FONTS = {"hi": "Noto Sans Devanagari", "mr": "Noto Sans Devanagari", "bn": "Noto Sans Bengali", "pa": "Noto Sans Gurmukhi",
         "ta": "Noto Sans Tamil", "te": "Noto Sans Telugu", "gu": "Noto Sans Gujarati", "kn": "Noto Sans Kannada",
         "ml": "Noto Sans Malayalam", "en": "Noto Sans"}
SENTENCE_END = re.compile(r"[.!?।॥…]$")
STOP = set("a an the of in on at to for and or with by from as is are was were be this that it its into over under then".split())


def font_for(lang: str) -> str:
    return FONTS.get(lang, "Noto Sans")


def target_size(fmt: str, resolution: int) -> tuple[int, int]:
    """fmt: landscape (16:9) | portrait (9:16, Shorts/Reels). resolution = short side-ish: 720 or 1080."""
    if resolution not in (720, 1080):
        raise ValueError("resolution must be 720 or 1080")
    long_side = 1280 if resolution == 720 else 1920
    if fmt == "landscape":
        return long_side, resolution
    if fmt == "portrait":
        return resolution, long_side
    raise ValueError("format must be landscape or portrait")


def chunk_text(text: str, limit: int = 2000) -> list[str]:
    """Split on sentence ends so a single TTS request never exceeds the limit."""
    text = text.strip()
    if len(text) <= limit:
        return [text]
    parts, cur = [], ""
    for sent in re.split(r"(?<=[.!?।॥])\s+", text):
        while len(sent) > limit:  # pathological sentence: hard split on a space
            cut = sent.rfind(" ", 0, limit) or limit
            parts.append((cur + " " + sent[:cut]).strip()); cur = ""; sent = sent[cut:].strip()
        if len(cur) + len(sent) + 1 > limit:
            parts.append(cur.strip()); cur = sent
        else:
            cur = (cur + " " + sent).strip()
    if cur:
        parts.append(cur)
    return [p for p in parts if p]


def search_query(visual_hint: str, max_words: int = 5) -> str:
    words = [w for w in re.findall(r"[A-Za-z']+", visual_hint or "") if w.lower() not in STOP]
    return " ".join(words[:max_words]) or "abstract background"


def words_from_alignment(alignment: dict | None, text: str, duration: float) -> list[dict]:
    """ElevenLabs gives per-CHARACTER times. Group into words on whitespace. Falls back to even spacing."""
    if alignment:
        chars = alignment.get("characters") or []
        st = alignment.get("character_start_times_seconds") or []
        en = alignment.get("character_end_times_seconds") or []
        if chars and len(chars) == len(st) == len(en):
            words, cur, s, e = [], "", None, None
            for ch, a, b in zip(chars, st, en):
                if ch.isspace():
                    if cur:
                        words.append({"w": cur, "s": s, "e": e}); cur, s = "", None
                    continue
                if s is None:
                    s = a
                cur += ch; e = b
            if cur:
                words.append({"w": cur, "s": s, "e": e})
            if words:
                return words
    toks = text.split()
    if not toks:
        return []
    # no per-word timing from the voice provider: spread time by word length, with a pause after sentence/comma marks
    weights = [len(w) + (6 if SENTENCE_END.search(w) else 3 if w[-1:] in ",;:" else 0) + 1 for w in toks]
    total, t, out = sum(weights), 0.0, []
    for w, wt in zip(toks, weights):
        d = duration * wt / total
        out.append({"w": w, "s": t, "e": t + d})
        t += d
    return out


def caption_events(words: list[dict], max_chars: int, max_lines: int = 2, max_span: float = 4.5) -> list[dict]:
    """Group words into on-screen captions: at most `max_lines` lines of `max_chars`; break at sentence ends or long spans."""
    events: list[dict] = []
    st = {"lines": [], "line": "", "start": None, "end": 0.0}

    def flush():
        if st["line"]:
            st["lines"].append(st["line"])
        if st["lines"] and st["start"] is not None:
            events.append({"start": st["start"], "end": st["end"], "lines": st["lines"]})
        st.update(lines=[], line="", start=None)

    for w in words:
        if st["start"] is not None and w["e"] - st["start"] > max_span:
            flush()
        cand = (st["line"] + " " + w["w"]).strip()
        if st["line"] and len(cand) > max_chars:
            if len(st["lines"]) + 1 >= max_lines:  # a new line would exceed the caption height: start a new caption
                flush()
                st["line"] = w["w"]
            else:
                st["lines"].append(st["line"])
                st["line"] = w["w"]
        else:
            st["line"] = cand
        if st["start"] is None:
            st["start"] = w["s"]
        st["end"] = w["e"]
        if SENTENCE_END.search(w["w"]):
            flush()
    flush()
    for a, b in zip(events, events[1:]):  # no overlaps; close tiny gaps so captions don't flicker
        a["end"] = min(max(a["end"], a["start"] + 0.4), b["start"])
        if b["start"] - a["end"] < 0.25:
            a["end"] = b["start"]
    return events


def _ts(t: float) -> str:
    cs = int(round(t * 100)); h, r = divmod(cs, 360000); m, r = divmod(r, 6000); s, c = divmod(r, 100)
    return f"{h}:{m:02d}:{s:02d}.{c:02d}"


def ass_document(events: list[dict], w: int, h: int, font: str, title: str | None = None, outro: str | None = None, dur: float = 0.0,
                 section: str | None = None, animate: bool = False) -> str:
    size = round(min(w, h) * 0.056)
    margin_v = round(h * (0.14 if h > w else 0.08))
    head = (f"[Script Info]\nScriptType: v4.00+\nPlayResX: {w}\nPlayResY: {h}\nWrapStyle: 0\nScaledBorderAndShadow: yes\n\n"
            "[V4+ Styles]\nFormat: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,"
            "StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding\n"
            f"Style: Default,{font},{size},&H00FFFFFF,&H000000FF,&H00101010,&H80000000,-1,0,0,0,100,100,0,0,1,{max(2, size // 14)},1,2,"
            f"{round(w * 0.06)},{round(w * 0.06)},{margin_v},1\n"
            f"Style: Title,{font},{round(min(w, h) * 0.085)},&H00FFFFFF,&H000000FF,&H00101010,&H80000000,-1,0,0,0,100,100,0,0,1,{max(3, size // 10)},2,5,"
            f"{round(w * 0.08)},{round(w * 0.08)},0,1\n"
            f"Style: Outro,{font},{round(min(w, h) * 0.06)},&H0000D4FF,&H000000FF,&H00101010,&H80000000,-1,0,0,0,100,100,0,0,1,{max(3, size // 12)},2,8,"
            f"{round(w * 0.06)},{round(w * 0.06)},{round(h * 0.07)},1\n\n[Events]\nFormat: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\n")
    body = ""
    esc = lambda t: t.replace("{", "(").replace("}", ")").replace("\n", " ")
    if title:
        body += f"Dialogue: 1,{_ts(0.4)},{_ts(3.6)},Title,,0,0,0,,{{\\fad(500,600)}}{esc(title)}\n"
    if outro and dur > 2.5:
        body += f"Dialogue: 1,{_ts(max(dur - 3.2, 0.2))},{_ts(max(dur - 0.3, 0.5))},Outro,,0,0,0,,{{\\fad(400,400)}}{esc(outro)}\n"
    if section and dur > 1.5:      # a heading that slides in when a new section starts
        x, y = round(w * 0.06), round(h * 0.09)
        body += (f"Dialogue: 1,{_ts(0.2)},{_ts(min(dur - 0.2, 3.0))},Outro,,0,0,0,,"
                 f"{{\\an7\\move({-w // 2},{y},{x},{y},0,350)\\fad(150,300)}}{esc(section)}\n")
    pop = "{\\fad(80,60)\\fscx90\\fscy90\\t(0,140,\\fscx100\\fscy100)}" if animate else ""
    for e in events:
        txt = pop + "\\N".join(l.replace("{", "(").replace("}", ")") for l in e["lines"])
        body += f"Dialogue: 0,{_ts(e['start'])},{_ts(e['end'])},Default,,0,0,0,,{txt}\n"
    return head + body


def max_chars_per_line(w: int, h: int, lang: str) -> int:
    base = 34 if w >= h else 22  # portrait is narrower
    return base - 4 if lang not in ("en",) else base  # Indic glyphs are wider


def _srt_ts(t: float) -> str:
    ms = int(round(t * 1000)); h, r = divmod(ms, 3600000); m, r = divmod(r, 60000); s, ms = divmod(r, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def srt_document(scenes_events: list[tuple[float, list[dict]]]) -> str:
    """scenes_events: [(scene_start_offset_seconds, caption_events)]. Upload as a caption track to YouTube."""
    out, n = [], 1
    for offset, events in scenes_events:
        for e in events:
            out.append(f"{n}\n{_srt_ts(offset + e['start'])} --> {_srt_ts(offset + e['end'])}\n" + "\n".join(e["lines"]) + "\n")
            n += 1
    return "\n".join(out)


def balance_lines(text: str, max_lines: int = 2) -> list[str]:
    """Split a short hook into 1-2 visually balanced lines."""
    words = text.split()
    if len(words) <= 1 or max_lines < 2:
        return [" ".join(words)]
    best = min(range(1, len(words)), key=lambda i: abs(len(" ".join(words[:i])) - len(" ".join(words[i:]))))
    return [" ".join(words[:best]), " ".join(words[best:])]


def thumb_ass(text: str, w: int, h: int, font: str, color: str = "&H00FFFFFF") -> str:
    """One big hook, bottom-left, thick outline. Colour is ASS &HAABBGGRR."""
    size = round(h * 0.17)
    txt = "\\N".join(l.replace("{", "(").replace("}", ")") for l in balance_lines(text))
    return ("[Script Info]\nScriptType: v4.00+\nPlayResX: %d\nPlayResY: %d\nWrapStyle: 2\nScaledBorderAndShadow: yes\n\n[V4+ Styles]\n"
            "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,"
            "Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding\n"
            "Style: Hook,%s,%d,%s,&H000000FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,%d,3,1,%d,%d,%d,1\n\n[Events]\n"
            "Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\nDialogue: 0,0:00:00.00,0:00:05.00,Hook,,0,0,0,,%s\n"
            % (w, h, font, size, color, max(6, size // 12), round(w * 0.05), round(w * 0.05), round(h * 0.07), txt))
