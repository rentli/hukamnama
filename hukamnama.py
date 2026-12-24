#!/usr/bin/env python3
"""Fetch the day's Hukamnama, check it, and draw it for the e-paper screens.

Text and published English: BaniDB (Khalis Foundation).
Cross-check: SGPC's own record for the same date.
The Gurmukhi is never edited. If the two sources disagree, nothing new is shown.
"""
import datetime as dt
import html
import json
import re
import sys
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, features

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "docs"
FONTS = ROOT / "fonts"
GURMUKHI = FONTS / "NotoSansGurmukhi-Bold.ttf"
ENGLISH = FONTS / "BarlowCondensed-Medium.ttf"
W, H = 960, 680  # one Waveshare 13.3" (K) screen
AMRITSAR = dt.timezone(dt.timedelta(hours=5, minutes=30))
BANIDB = "https://api.banidb.com/v2/hukamnamas/{y}/{m}/{d}"
SGPC = "https://hs.sgpc.net/hssearchhukmanamaTestCalender.php"
# If SGPC can't be reached, wait until this hour (UTC) before relying on BaniDB alone.
ALONE_AFTER_UTC = 5


class NotReady(Exception):
    """The day's Hukamnama isn't available yet."""


class Mismatch(Exception):
    """The two sources disagree, so nothing is shown."""


# ---------- fetching ----------

def get_json(url, data=None):
    headers = {"Accept": "application/json", "User-Agent": "home-hukamnama-display/1.0"}
    body = None
    if data is not None:
        body = urllib.parse.urlencode(data).encode()
        headers["X-Requested-With"] = "XMLHttpRequest"
    request = urllib.request.Request(url, data=body, headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8-sig"))


def fetch_banidb(day):
    try:
        return get_json(BANIDB.format(y=day.year, m=day.month, d=day.day))
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise NotReady("BaniDB has no Hukamnama for this date yet") from error
        raise


def fetch_sgpc(day):
    """SGPC's record, or None if it can't be reached or has nothing yet."""
    try:
        found = get_json(SGPC, {"selected_date": day.isoformat()})
        record = found.get("hukamnama") or {}
        if found.get("supported") is not True or record.get("date") != day.isoformat():
            return None
        return {"ang": int(record["ang"]), "text": record["ghukamnama"]}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print(f"SGPC check unavailable: {error}")
        return None


# ---------- choosing the lines ----------

NUMBERED_END = re.compile(r"॥\s*[੦-੯]+\s*॥(\s*[੦-੯]+\s*॥)*\s*$")
RAHAO = re.compile(r"ਰਹਾਉ\s*(ਦੂਜਾ\s*)?॥?\s*$")
HEADING_WORD = re.compile(r"(^|\s)(ਮਹਲਾ|ਮਹਲੁ|ਮਃ|ਘਰੁ)(\s|$)")
HEADING_ALONE = re.compile(r"^(ਸਲੋਕੁ?|ਸਲੋਕ|ਪਉੜੀ|ਡਖਣਾ|ਡਖਣੇ|ਛੰਤੁ?|ਅਸਟਪਦੀ|ਪਦ)\s*॥?$")


def is_heading(text):
    text = text.strip()
    if text.startswith("ੴ") or HEADING_ALONE.match(text):
        return True
    return bool(HEADING_WORD.search(text)) and len(text.split()) <= 10


def choose(verses):
    """The Rahao (with the lines that belong to it), or else the opening lines."""
    texts = [v["verse"]["unicode"].strip() for v in verses]
    for i, text in enumerate(texts):
        if not RAHAO.search(text):
            continue
        start = i
        while start > 0:
            before = texts[start - 1]
            if is_heading(before) or NUMBERED_END.search(before) or RAHAO.search(before):
                break
            start -= 1
        # A very long Rahao: keep its last two lines, always whole.
        if i - start > 2:
            start = i - 1
        return "Rahao", verses[start:i + 1]
    body = [n for n, text in enumerate(texts) if not is_heading(text)]
    if not body:
        raise ValueError("No lines of Gurbani found")
    first = body[0]
    more = (not NUMBERED_END.search(texts[first])
            and first + 1 < len(texts) and not is_heading(texts[first + 1]))
    return "Opening lines", verses[first:first + (2 if more else 1)]


def english_of(verse):
    options = (verse.get("translation") or {}).get("en") or {}
    for key in ("bdb", "ssk", "ms"):
        text = (options.get(key) or "").strip()
        if text:
            # Remove only the verse numbers and the "Pause" marker.
            text = re.sub(r"\|\|[\s\d|]*(\|*\s*Pause\s*\|*)?[\s\d|]*", " ", text)
            return re.sub(r"\s+", " ", text).strip()
    return ""


# ---------- cross-checking ----------

def letters(text):
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\u0A4D\u0A39", "\u0A51").replace("\u0A4D\u0A2F", "\u0A75")
    text = text.replace("\u0A02", "\u0A70")
    return re.sub(r"[^\u0A01-\u0A65\u0A70-\u0A75]", "", text)


def closest(needle, haystack):
    """Fewest letter changes needed to find needle somewhere inside haystack."""
    row = [0] * (len(haystack) + 1)
    for i, a in enumerate(needle, 1):
        new = [i]
        for j, b in enumerate(haystack, 1):
            new.append(min(row[j] + 1, new[j - 1] + 1, row[j - 1] + (a != b)))
        row = new
    return min(row)


def agrees(lines, sgpc):
    """Are these lines in SGPC's text for the day? (Spellings differ by a letter or two.)"""
    ours = letters(re.sub(r"ਰਹਾਉ", "", "".join(v["verse"]["unicode"] for v in lines)))
    theirs = letters(sgpc["text"].replace("ਰਹਾਉ", ""))
    return closest(ours, theirs) <= max(3, round(len(ours) * 0.06))


def within(text, sgpc_letters):
    ours = letters(text.replace("ਰਹਾਉ", ""))
    return ours in sgpc_letters or closest(ours, sgpc_letters) <= max(2, round(len(ours) * 0.06))


def only_todays(verses, sgpc):
    """Long Banis are read a section at a time, but BaniDB may give the whole Bani.
    Keep the lines SGPC has for the day, and the headings."""
    theirs = letters(sgpc["text"].replace("ਰਹਾਉ", ""))
    kept = [v for v in verses
            if is_heading(v["verse"]["unicode"]) or within(v["verse"]["unicode"], theirs)]
    return kept if any(not is_heading(v["verse"]["unicode"]) for v in kept) else verses


def is_opening(line, sgpc):
    ours = letters(line["verse"]["unicode"])
    start = letters(sgpc["text"])[:len(ours) + 3]
    return closest(ours, start) <= max(2, round(len(ours) * 0.06))


def build(day, banidb, sgpc, allow_alone):
    given = banidb["date"]["gregorian"]
    if (given["year"], given["month"], given["date"]) != (day.year, day.month, day.day):
        raise NotReady("BaniDB is still showing another day")
    shabads = banidb["shabads"]
    verses = [v for s in shabads for v in s["verses"]]
    if sgpc is not None:
        verses = only_todays(verses, sgpc)
    kind, lines = choose(verses)
    if sgpc is None and not allow_alone:
        raise NotReady("Waiting for SGPC, to check the text")
    if sgpc is not None and not agrees(lines, sgpc):
        raise Mismatch("BaniDB and SGPC have different text for this date")
    if sgpc is not None and kind == "Opening lines" and not is_opening(lines[0], sgpc):
        kind = "Lines from the day's Hukamnama"
    owner = next((s for s in shabads if lines[0] in s["verses"]), shabads[0])
    info = owner["shabadInfo"]
    return {
        "date": day.isoformat(),
        "kind": kind,
        "gurmukhi": [v["verse"]["unicode"].strip() for v in lines],
        "english": " ".join(filter(None, (english_of(v) for v in lines))),
        "raag": (info.get("raag") or {}).get("english") or "",
        "writer": (info.get("writer") or {}).get("english") or "",
        "ang": lines[0].get("pageNo") or info["pageNo"],
        "checked": sgpc is not None,
        "full": [{"g": v["verse"]["unicode"].strip(), "e": english_of(v),
                  "heading": is_heading(v["verse"]["unicode"]),
                  "chosen": any(v is c for c in lines)} for v in verses],
    }


# ---------- drawing ----------

def font(path, size):
    return ImageFont.truetype(str(path), size, layout_engine=ImageFont.Layout.RAQM)


def for_drawing(text):
    """Put vowel signs before the udaat mark, the order fonts expect. No letter changes."""
    return re.sub(r"(\u0A51)([\u0A3E-\u0A4C\u0A70\u0A71]+)", r"\2\1", text)


def words_of(text):
    """Words, keeping each ॥ and verse number with the word before it."""
    out = []
    for word in for_drawing(text).split():
        if out and re.fullmatch(r"[॥।੦-੯]+", word):
            out[-1] += " " + word
        else:
            out.append(word)
    return out


def wrap(words, face, width):
    lines, line = [], ""
    for word in words:
        trial = f"{line} {word}".strip()
        if line and face.getlength(trial) > width:
            lines.append(line)
            line = word
        else:
            line = trial
    if line:
        lines.append(line)
    return lines


def balanced(words, face, width):
    """Wrap to the fewest lines, then even them out. None if a word is too wide."""
    if any(face.getlength(word) > width for word in words):
        return None
    count = len(wrap(words, face, width))
    low, high = 0, width
    while high - low > 4:
        middle = (low + high) / 2
        fits = all(face.getlength(word) <= middle for word in words)
        if fits and len(wrap(words, face, middle)) == count:
            high = middle
        else:
            low = middle
    return wrap(words, face, high)


def gurmukhi_lines(item, size, width):
    face, rows = font(GURMUKHI, size), []
    for text in item["gurmukhi"]:
        part = balanced(words_of(text), face, width)
        if part is None:
            return face, None
        rows += part
    return face, rows


def english_lines(item, size, width):
    face = font(ENGLISH, size)
    return face, balanced(item["english"].split(), face, width)


def footer(draw, left, right=None):
    y, margin = H - 34, 40
    draw.line((margin, H - 66, W - margin, H - 66), fill=0, width=3)
    size = 38
    while right and font(ENGLISH, size).getlength(left + right) > W - 2 * margin - 40:
        size -= 1
    face = font(ENGLISH, size)
    if right:
        draw.text((margin, y), left, font=face, fill=0, anchor="lm")
        draw.text((W - margin, y), right, font=face, fill=0, anchor="rm")
    else:
        while face.getlength(left) > W - 2 * margin:
            size -= 1
            face = font(ENGLISH, size)
        draw.text((W / 2, y), left, font=face, fill=0, anchor="mm")


def blocks(draw, parts):
    """Centre blocks of text in the space above the footer. parts: (face, rows, step)."""
    top, bottom, gap = 18, H - 78, 22
    total = sum(len(rows) * step for _, rows, step in parts) + gap * (len(parts) - 1)
    y = top + (bottom - top - total) / 2
    for face, rows, step in parts:
        for row in rows:
            draw.text((W / 2, y + step * 0.74), row, font=face, fill=0, anchor="ms")
            y += step
        y += gap


def room():
    return H - 78 - 18


def crisp(image):
    return image.point(lambda p: 255 if p > 140 else 0).convert("1", dither=Image.Dither.NONE)


def canvas():
    image = Image.new("L", (W, H), 255)
    return image, ImageDraw.Draw(image)


G_STEP, E_STEP = 1.32, 1.16


def draw_single(item, when, source):
    width = W - 70
    for size in range(104, 25, -1):
        g_face, g_rows = gurmukhi_lines(item, size, width)
        if g_rows is None:
            continue
        parts = [(g_face, g_rows, size * G_STEP)]
        if item["english"]:
            small = max(30, round(size * 0.66))
            e_face, e_rows = english_lines(item, small, width)
            if e_rows is None:
                continue
            parts.append((e_face, e_rows, small * E_STEP))
        if sum(len(r) * s for _, r, s in parts) + 22 * (len(parts) - 1) <= room():
            image, draw = canvas()
            blocks(draw, parts)
            footer(draw, when, source)
            return crisp(image)
    raise ValueError("The text does not fit on one screen")


def draw_half(lines_at, item, step_by, foot, largest):
    for size in range(largest, 25, -1):
        face, rows = lines_at(item, size, W - 70)
        if rows and len(rows) * size * step_by <= room():
            image, draw = canvas()
            blocks(draw, [(face, rows, size * step_by)])
            footer(draw, foot)
            return crisp(image)
    raise ValueError("The text does not fit on the screen")


def labels(item):
    day = dt.date.fromisoformat(item["date"])
    when = f"{day:%A} {day.day} {day:%B}"
    source = ", ".join(filter(None, (item["raag"], item["writer"], f"Ang {item['ang']}")))
    return when, source


def draw_all(item):
    when, source = labels(item)
    images = {
        "single": draw_single(item, when, source),
        "left": draw_half(gurmukhi_lines, item, G_STEP, when, 124),
        "right": draw_half(english_lines, {**item, "english": item["english"] or "No English today"},
                           E_STEP, source, 112),
    }
    OUT.mkdir(exist_ok=True)
    for name, image in images.items():
        image.save(OUT / f"{name}.png")
        (OUT / f"{name}.bin").write_bytes(image.tobytes())  # 1 bit per dot, 1 = white


# ---------- the web page ----------

PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>Hukamnama display</title>
<style>
:root{{color-scheme:light dark;--bg:#f4f2ec;--ink:#24231f;--soft:#69655b;--line:#d5d0c3}}
@media(prefers-color-scheme:dark){{:root{{--bg:#1d1c19;--ink:#eeeae0;--soft:#aaa597;--line:#423f37}}}}
body{{margin:0 auto;max-width:760px;padding:24px 16px 48px;background:var(--bg);color:var(--ink);
font:17px/1.5 system-ui,sans-serif}}
h1{{font-size:1.5rem;margin:0 0 4px}}h2{{font-size:1.1rem;margin:36px 0 10px}}
p{{margin:0 0 12px}}.soft{{color:var(--soft)}}a{{color:inherit}}
.frame{{display:flex;gap:2%;padding:4%;border:10px solid #a97942;background:#ebe8e0}}
.frame img{{display:block;width:100%;min-width:0;flex:1;mix-blend-mode:multiply}}
.two{{padding:8% 1.5%}}table{{border-collapse:collapse;width:100%}}
td{{padding:8px 8px 8px 0;border-top:1px solid var(--line);vertical-align:top}}
</style>
<h1>{title}</h1><p class="soft">{status}</p>
<h2>One 13.3 inch screen</h2><div class="frame"><img src="single.png?{v}" alt="{alt}"></div>
<h2>Two 13.3 inch screens</h2><div class="frame two"><img src="left.png?{v}" alt="Gurmukhi"><img src="right.png?{v}" alt="English"></div>
<p><a href="full.html">Read the full Hukamnama</a></p>
<h2>Compare it</h2><p>Check the lines against
<a href="https://hs.sgpc.net/">SGPC</a> or <a href="https://www.sikhnet.com/hukam">SikhNet</a>.</p>
<h2>Recent days</h2><table>{rows}</table>
<p class="soft" style="margin-top:28px">Gurbani and translation from BaniDB by Khalis Foundation.</p></html>
"""


FULL = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>Hukamnama, {title}</title>
<style>
@font-face{{font-family:G;src:url(gurmukhi.ttf)}}
:root{{color-scheme:light dark;--bg:#f6f3ec;--ink:#24231f;--soft:#6b665b;--line:#d8d2c4;--mark:#efe6d2}}
@media(prefers-color-scheme:dark){{:root{{--bg:#1c1b18;--ink:#efebe2;--soft:#aaa597;--line:#3f3c35;--mark:#2d2a22}}}}
body{{margin:0 auto;max-width:680px;padding:28px 18px 56px;background:var(--bg);color:var(--ink);
font:18px/1.55 system-ui,sans-serif}}
h1{{font-size:1.35rem;margin:0}}.soft{{color:var(--soft)}}a{{color:inherit}}
.top{{border-bottom:1px solid var(--line);padding-bottom:14px;margin-bottom:8px}}
.l{{padding:14px 10px;border-bottom:1px solid var(--line)}}
.g{{font-family:G,"Gurmukhi MN","Noto Sans Gurmukhi",sans-serif;font-size:1.45rem;line-height:1.7;font-weight:700}}
.e{{margin-top:4px}}.h .g{{font-size:1.1rem;color:var(--soft)}}
.c{{background:var(--mark);border-radius:8px}}.tag{{font-size:.8rem;color:var(--soft);margin-bottom:2px}}
</style>
<div class="top"><h1>{title}</h1><div class="soft">{source}</div>{note}</div>
{lines}
<p class="soft" style="margin-top:24px">Compare it with <a href="https://hs.sgpc.net/">SGPC</a>
or <a href="https://www.sikhnet.com/hukam">SikhNet</a>.
Gurbani and translation from BaniDB by Khalis Foundation.</p></html>
"""


def write_full(item):
    when, source = labels(item)
    rows, labelled = [], False
    for line in item.get("full") or [{"g": g, "e": "", "heading": False, "chosen": True}
                                     for g in item["gurmukhi"]]:
        cls = "l" + (" h" if line["heading"] else "") + (" c" if line["chosen"] else "")
        tag = ""
        if line["chosen"] and not labelled:
            tag, labelled = f'<div class="tag">{html.escape(item["kind"])}, shown on the screen</div>', True
        # keep each ॥ and verse number on the same line as the word before it
        gurbani = re.sub(r"\s+(?=[॥।੦-੯])", "\u00a0", html.escape(line["g"]))
        english = f'<div class="e">{html.escape(line["e"])}</div>' if line["e"] else ""
        rows.append(f'<div class="{cls}">{tag}<div class="g" lang="pa">{gurbani}</div>{english}</div>')
    note = "" if item.get("checked") else '<div class="soft">Not yet checked with SGPC.</div>'
    (OUT / "full.html").write_text(FULL.format(
        title=html.escape(when), source=html.escape(source), note=note, lines="\n".join(rows)),
        encoding="utf-8")
    font = OUT / "gurmukhi.ttf"
    if not font.exists():
        font.write_bytes(GURMUKHI.read_bytes())


def write_page(item, status, log):
    when, source = labels(item)
    rows = "".join(
        f"<tr><td>{html.escape(d['date'])}</td><td>Ang {d['ang']}<br>"
        f"<span class='soft'>{html.escape(d['kind'])}</span></td>"
        f"<td>{'Matches SGPC' if d['checked'] else 'Not checked with SGPC'}</td></tr>"
        for d in log)
    (OUT / "index.html").write_text(PAGE.format(
        title=html.escape(when), status=html.escape(status), v=item["date"],
        alt=html.escape(source), rows=rows), encoding="utf-8")


# ---------- the daily run ----------

def load(name, default):
    path = OUT / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def save(name, value):
    OUT.mkdir(exist_ok=True)
    (OUT / name).write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")


def run(now):
    if not features.check("raqm"):
        sys.exit("Gurmukhi can't be drawn correctly here: the Raqm text library is missing")
    today = now.astimezone(AMRITSAR).date()
    current, log = load("latest.json", None), load("log.json", [])
    problem = None
    for day in (today, today - dt.timedelta(days=1)):
        have = current and dt.date.fromisoformat(current["date"])
        if have and (have > day or (have == day and current["checked"] and "full" in current)):
            break
        try:
            alone = day < today or now.astimezone(dt.timezone.utc).hour >= ALONE_AFTER_UTC
            item = build(day, fetch_banidb(day), fetch_sgpc(day), alone)
        except NotReady as reason:
            print(f"{day}: not ready. {reason}")
            problem = problem or str(reason)
            continue
        except Mismatch as reason:
            print(f"{day}: held back. {reason}")
            problem = f"Held back: {reason}"
            continue
        except (OSError, ValueError, KeyError, TypeError) as error:
            print(f"{day}: failed. {type(error).__name__}: {error}")
            problem = problem or "The Hukamnama service could not be read"
            continue
        draw_all(item)
        save("latest.json", item)
        log = [item] + [d for d in log if d["date"] != item["date"]]
        save("log.json", log[:14])
        current = item
        print(f"{day}: ready. Ang {item['ang']}, {item['kind']}, checked with SGPC: {item['checked']}")
        break
    if current is None:
        sys.exit("No Hukamnama could be prepared. See the messages above.")
    if current["date"] == today.isoformat():
        status = f"{current['kind']} shown. " + (
            "Matches SGPC's text for this date." if current["checked"] else "Not yet checked with SGPC.")
        if problem:
            status += f" {problem}."
    else:
        status = f"Showing an earlier day. {problem or 'The next one is not ready yet'}."
    write_page(current, status, log[:14])
    write_full(current)


if __name__ == "__main__":
    run(dt.datetime.now(dt.timezone.utc))
