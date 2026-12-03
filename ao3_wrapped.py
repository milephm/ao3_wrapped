"""AO3 Wrapped v2 - story-card renderer (template).

Draws a 1080x1920 "ticket stub / memory box" Wrapped from the JSON exported by the AO3 Wrapped
userscript (ao3_wrapped_<year>_readings.json, plus the optional ..._deleted.json). Pure Pillow + numpy,
no template PNGs needed. Cards whose data is missing are skipped; see CARDS at the bottom.
AO3_Wrapped_2026.ipynb imports this file; it also runs on its own:

    python ao3_wrapped.py ao3_wrapped_2026_readings.json --out my_wrapped

Fonts are read from fonts/ next to this file (change with --fonts).
"""
import argparse
import hashlib
import json
import os
import re
import statistics
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------- design tokens
W, H = 1080, 1920
INSET = 32            # ticket body inset from the canvas edge
RADIUS = 44
PERF_Y = 1690         # perforation line between card body and stub
MX = 96               # content margin
CW = W - 2 * MX       # content width (888)

RED = (153, 0, 0)
DEEP = (92, 0, 0)
INK = (17, 17, 17)
PAPER = (244, 239, 230)
PINK = (255, 140, 140)
WHITE = (255, 255, 255)
MUTE_D = (120, 112, 104)   # muted text on paper
MUTE_L = (190, 180, 175)   # muted text on dark
RATING_COL = {
    "General Audiences": (148, 201, 14),
    "Teen And Up Audiences": (234, 215, 15),
    "Mature": (235, 116, 0),
    "Explicit": (168, 4, 3),
    "Not Rated": (160, 160, 160),
}
RATING_SHORT = {"General Audiences": "General", "Teen And Up Audiences": "Teen+",
                "Mature": "Mature", "Explicit": "Explicit", "Not Rated": "Not Rated"}

FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
# Noto Sans CJK draws Chinese, Japanese, Korean, Greek and Cyrillic (the notebook downloads it)
CJK_FONT_FILE = "NotoSansCJKsc-Bold.otf"


def set_font_dir(path):
    global FONT_DIR
    FONT_DIR = path
    _font.cache_clear()


# ---------------------------------------------------------------- mixed-script text
WIDE = r"ᄀ-ᇿ⺀-鿿가-힯豈-﫿︰-﹏＀-￯"
TOKEN = re.compile(rf"[{WIDE}]|[^\s{WIDE}/]+/?|/|\s+")


def _clean(s):
    # drop emoji / variation selectors the fonts cannot draw
    return "".join(ch for ch in str(s) if ord(ch) < 0x1F000 and not 0xFE00 <= ord(ch) <= 0xFE0F)


def _is_wide(ch):
    o = ord(ch)
    return o > 0x24F and not (0x2000 <= o <= 0x206F or 0x20A0 <= o <= 0x20CF or o in (0x2190, 0x2192, 0x00D7))


@lru_cache(maxsize=256)
def _font(kind, size):
    if kind == "lat":
        return ImageFont.truetype(os.path.join(FONT_DIR, "LeagueSpartan-Bold.ttf"), size)
    p = os.path.join(FONT_DIR, CJK_FONT_FILE)
    if os.path.exists(p):
        return ImageFont.truetype(p, max(8, int(size * 0.86)))
    return ImageFont.truetype(os.path.join(FONT_DIR, "LeagueSpartan-Bold.ttf"), size)


def _runs(s):
    out = []
    for ch in s:
        k = "cjk" if _is_wide(ch) else "lat"
        if out and out[-1][0] == k:
            out[-1][1] += ch
        else:
            out.append([k, ch])
    return out


def tw(s, size):
    return sum(_font(k, size).getlength(t) for k, t in _runs(s))


def text(d, x, y, s, size, fill, align="l"):
    """Draw one line. y is the top of the cap height; returns the drawn width."""
    s = _clean(s)
    w = tw(s, size)
    x0 = x - w / 2 if align == "m" else x - w if align == "r" else x
    base = y + size * 0.74
    for k, t in _runs(s):
        f = _font(k, size)
        d.text((x0, base), t, font=f, fill=fill, anchor="ls")
        x0 += f.getlength(t)
    return w


def ellipsize(s, size, max_w):
    if tw(s, size) <= max_w:
        return s
    while s and tw(s + "…", size) > max_w:
        s = s[:-1]
    return s.rstrip() + "…"


def wrap(s, size, max_w, max_lines=None):
    s = _clean(s)
    lines, cur = [], ""
    for tok in TOKEN.findall(s):
        if tok.isspace():
            cur += " " if cur else ""
            continue
        cand = cur + tok
        if tw(cand, size) <= max_w or not cur.strip():
            cur = cand
        else:
            lines.append(cur.rstrip())
            cur = tok
    if cur.strip():
        lines.append(cur.rstrip())
    fixed = []  # hard-split single tokens wider than the box
    for ln in lines:
        while tw(ln, size) > max_w and len(ln) > 1:
            i = len(ln)
            while i > 1 and tw(ln[:i], size) > max_w:
                i -= 1
            fixed.append(ln[:i])
            ln = ln[i:]
        fixed.append(ln)
    if max_lines and len(fixed) > max_lines:
        fixed = fixed[:max_lines]
        fixed[-1] = ellipsize(fixed[-1] + "…", size, max_w)
    return fixed


def fit(s, max_w, start, minimum, max_lines=1):
    """Largest size (start..minimum) at which s fits in max_lines lines."""
    for size in range(start, minimum - 1, -2):
        lines = wrap(s, size, max_w)
        if len(lines) <= max_lines:
            return size, lines
    return minimum, wrap(s, minimum, max_w, max_lines)


def block(d, x, y, s, size, fill, max_w=CW, align="l", lh=1.12, max_lines=None):
    lines = wrap(s, size, max_w, max_lines)
    for i, ln in enumerate(lines):
        text(d, x, y + i * size * lh, ln, size, fill, align)
    return y + len(lines) * size * lh


def fit_block(d, x, y, s, max_w, start, minimum, fill, max_lines=2, align="l", lh=1.05):
    size, lines = fit(s, max_w, start, minimum, max_lines)
    for i, ln in enumerate(lines):
        text(d, x, y + i * size * lh, ln, size, fill, align)
    return y + len(lines) * size * lh, size


def pill(d, x, y, s, size, bg, fg, pad_x=None, max_w=None, outline=None):
    pad_x = pad_x if pad_x is not None else int(size * 0.62)
    s = _clean(s)
    if max_w:
        s = ellipsize(s, size, max_w - 2 * pad_x)
    w = tw(s, size) + 2 * pad_x
    h = int(size * 1.55)
    d.rounded_rectangle((x, y, x + w, y + h), radius=h // 2, fill=bg, outline=outline, width=3 if outline else 0)
    text(d, x + pad_x, y + (h - size * 0.74) / 2 - 1, s, size, fg)
    return w, h


# ---------------------------------------------------------------- backgrounds & chrome
def gradient(colors, angle=90):
    """Linear gradient through colors; angle 90 = top->bottom, 45 = diagonal."""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    a = np.deg2rad(angle)
    t = (xx * np.cos(a) + yy * np.sin(a))
    t = (t - t.min()) / (t.max() - t.min())
    cols = np.array(colors, dtype=np.float32)
    seg = t * (len(cols) - 1)
    i = np.clip(seg.astype(int), 0, len(cols) - 2)
    f = (seg - i)[..., None]
    arr = cols[i] * (1 - f) + cols[i + 1] * f
    return Image.fromarray(arr.astype(np.uint8), "RGB")


def flat(c):
    return Image.new("RGB", (W, H), c)


def grain(img, amount=7, seed=7):
    rng = np.random.default_rng(seed)
    arr = np.asarray(img).astype(np.int16)
    noise = rng.normal(0, amount, (H, W, 1)).astype(np.int16)
    return Image.fromarray(np.clip(arr + noise, 0, 255).astype(np.uint8), "RGB")


def barcode(d, x, y, w, h, key, fill):
    digest = hashlib.sha256(key.encode("utf-8")).digest()
    cx = x
    i = 0
    while cx < x + w - 6:
        b = digest[i % len(digest)]
        bw = 2 + b % 5
        if i % 2 == 0:
            d.rectangle((cx, y, min(cx + bw, x + w), y + h), fill=fill)
        cx += bw + 2 + (b >> 5)
        i += 1


def ticket(img, label, theme, year, backdrop, key=""):
    """What every card function returns; render_all() adds the numbered chrome once it knows the card count."""
    return {"img": img, "label": label, "theme": theme, "year": year, "backdrop": backdrop, "key": key}


def finish(canvas, idx, total, label, theme, year, backdrop, key=""):
    """Ticket chrome: kicker, stub with perforation, notches, rounded body on a backdrop."""
    fg = theme["fg"]
    d = ImageDraw.Draw(canvas)
    text(d, MX, 76, f"AO3 WRAPPED {year}", 28, fg)
    text(d, W - MX, 76, f"{idx:02d} / {total:02d}", 28, fg, "r")
    # stub
    sb = theme.get("stub", theme["bg_hint"])
    d.rectangle((0, PERF_Y, W, H), fill=sb)
    sfg = theme.get("stub_fg", fg)
    for x in range(INSET + 50, W - INSET - 40, 34):
        d.rectangle((x, PERF_Y - 2, x + 16, PERF_Y + 2), fill=sfg)
    text(d, MX, PERF_Y + 64, f"No.{idx:02d}", 64, sfg)
    text(d, MX, PERF_Y + 146, label.upper(), 26, sfg)
    barcode(d, W - MX - 300, PERF_Y + 62, 300, 96, key or label, sfg)
    # body mask: rounded rect minus perforation notches
    mask = Image.new("L", (W, H), 0)
    m = ImageDraw.Draw(mask)
    m.rounded_rectangle((INSET, INSET, W - INSET, H - INSET), radius=RADIUS, fill=255)
    r = 36
    for cx in (INSET, W - INSET):
        m.ellipse((cx - r, PERF_Y - r, cx + r, PERF_Y + r), fill=0)
    out = Image.composite(canvas, flat(backdrop), mask)
    return grain(out, seed=idx)


THEMES = {
    "paper": {"fg": INK, "accent": RED, "mute": MUTE_D, "bg_hint": PAPER, "stub": (232, 224, 212)},
    "red": {"fg": WHITE, "accent": PINK, "mute": (240, 190, 190), "bg_hint": RED, "stub": DEEP},
    "ink": {"fg": WHITE, "accent": PINK, "mute": MUTE_L, "bg_hint": INK, "stub": (34, 30, 30)},
}


def title(d, y, kicker, headline, theme, size=84, max_lines=3):
    # kicker is unused: cards open straight on the headline
    end, _ = fit_block(d, MX, y + 56, headline, CW, size, 52, theme["fg"], max_lines=max_lines, lh=1.02)
    return end + 24


# ---------------------------------------------------------------- data cleaning
def clean_fandom(f):
    f = _clean(f).strip()
    if " | " in f:
        parts = [p.strip() for p in f.split(" | ")]
        latin = [p for p in parts if not any(_is_wide(c) for c in p)]
        f = latin[-1] if latin else parts[0]
        f = f.split(" - ")[0]  # "Quánzhí Gāoshǒu - Húdié Lán" -> drop the author part
    f = re.sub(r"\s*\((Video Game|Anime|Manga|Anime & Manga|TV|Movie|Movies|Cartoon|Comics|Web Series|"
               r"Webcomic|Novel|Light Novel|Donghua|Manhua|Manhwa|Video Games|Visual Novel)[^)]*\)$", "", f)
    f = re.sub(r"\s*-\s*[^-|]+ \(Author\)$", "", f)
    f = re.sub(r"\s*-\s*Fandom$", "", f)
    if f in ("原创作品", "Original Work - Fandom", "Original"):
        f = "Original Work"
    return f.strip() or "Unknown"


def clean_tag(t):
    t = _clean(t).strip()
    t = re.sub(r"\s*\([^()]*\)$", "", t)          # strip "(Genshin Impact)"
    t = re.sub(r"\s*-\s*Character$", "", t)
    # "Kong | Aether/Sandrone" -> "Aether/Sandrone": keep the last alias of each name
    t = re.sub(r"[^/&|]+\|\s*", "", t)
    return t.strip()


def split_ship(s):
    for sep in ("/", " & "):
        if sep in s:
            a, b = s.split(sep, 1)
            return a.strip(), b.strip(), sep.strip()
    return s, None, None


def top(counter, n, exclude=()):
    return [(k, v) for k, v in counter.most_common(n + len(exclude)) if k not in exclude][:n]


def words_comment(n):
    for lim, c in [(50_000, "Congrats, it seems that you touch grass."), (120_000, "That's a whole novel!"),
                   (450_000, "That's a fantasy trilogy, give or take."),
                   (1_000_000, "That's roughly the whole Harry Potter series."),
                   (3_000_000, "That's a few Song of Ice & Fire series."),
                   (10**12, "Libraries are taking notes.")]:
        if n < lim:
            return c


def trope_comment(t):
    t = t.lower()
    table = [(("fluff and angst", "fluff and smut"), "Because why not both?"),
             (("angst with a happy ending",), "We all need the happy ending."),
             (("hurt/comfort",), "... emphasis on comfort."),
             (("fluff",), "Keeping your dentist busy."),
             (("angst", "whump", "character death", "hurt no comfort"), "...Are you okay, friend?"),
             (("slow burn", "pining", "friends to lovers"), "I can smell the pine trees from here."),
             (("enemies to lovers",), "Ohh, you wanna kiss me so bad."),
             (("smut", "sexual content", "porn", "explicit sexual content"), "Bonk??"),
             (("established relationship",), "Ah yes, the domesticity."),
             (("alternate universe", "au"), "Canon? What canon?"),
             (("humor", "crack"), "Better laugh than cry, right?"),
             (("dead dove",), "Close that fridge!")]
    for keys, c in table:
        if any(k in t for k in keys):
            return c
    return "Never gets old."


def analyze(data, year=None, fics_to_exclude=(), authors_to_exclude=(), tags_to_exclude=(), deleted=None):
    seen, fics = set(), []
    for x in data:
        try:
            dt = datetime.strptime(x["visited_date"].strip(), "%d %b %Y").date()
        except (KeyError, ValueError):
            continue
        if x.get("link") in seen or x.get("title") in fics_to_exclude:
            continue
        if any(a in authors_to_exclude for a in x.get("authors", [])):
            continue
        seen.add(x.get("link"))
        fics.append(dict(x, date=dt))
    if year is None:
        year = Counter(f["date"].year for f in fics).most_common(1)[0][0]
    fics = [f for f in fics if f["date"].year == year]
    if not fics:
        raise ValueError(f"No fics found for {year}")

    S = {"year": year, "n": len(fics)}
    wc = [int(f.get("words") or 0) for f in fics]
    S["words"] = sum(wc)
    S["median_words"] = int(statistics.median(wc))
    S["hours"] = S["words"] / 250 / 60
    S["novels"] = S["words"] / 90_000
    by_len = sorted(fics, key=lambda f: f.get("words") or 0, reverse=True)
    S["longest"] = by_len[:3]

    fandoms = Counter(clean_fandom(fd) for f in fics for fd in set(f.get("fandoms", [])))
    S["fandoms"] = fandoms
    S["n_fandoms"] = len(fandoms)
    S["ships"] = Counter(clean_tag(r) for f in fics for r in f.get("relationships", []) if clean_tag(r))
    S["chars"] = Counter(clean_tag(c) for f in fics for c in set(f.get("characters", [])) if clean_tag(c))
    S["tags"] = Counter(clean_tag(t) for f in fics for t in f.get("freeforms", [])
                        if clean_tag(t) and t not in tags_to_exclude)
    authors = Counter(a for f in fics for a in f.get("authors", []))
    S["anon"] = authors.get("Anonymous", 0) + authors.get("orphan_account", 0)
    S["authors"] = Counter({a: c for a, c in authors.items() if a not in ("Anonymous", "orphan_account")})
    S["ratings"] = Counter(f.get("rating") or "Not Rated" for f in fics)
    S["rating_tags"] = {r: Counter(clean_tag(t) for f in fics if (f.get("rating") or "Not Rated") == r
                                   for t in f.get("freeforms", []) if t not in tags_to_exclude)
                        for r in S["ratings"]}
    S["langs"] = Counter((f.get("language") or "Unknown").strip() for f in fics)

    daily = Counter(f["date"] for f in fics)
    S["daily"] = daily
    S["active_days"] = len(daily)
    busiest = max(daily.items(), key=lambda kv: (kv[1], kv[0]))
    S["busiest"] = busiest
    streak = best = 0
    prev = None
    best_end = None
    for dd in sorted(daily):
        streak = streak + 1 if prev and dd - prev == timedelta(days=1) else 1
        if streak > best:
            best, best_end = streak, dd
        prev = dd
    S["streak"], S["streak_end"] = best, best_end
    S["weekday"] = Counter(dd.weekday() for f in fics for dd in [f["date"]])
    S["monthly"] = Counter(f["date"].month for f in fics)
    eras = {}
    for m in range(1, 13):
        c = Counter(clean_fandom(fd) for f in fics if f["date"].month == m for fd in set(f.get("fandoms", [])))
        if c:
            eras[m] = c.most_common(1)[0]
    S["eras"] = eras

    buckets = [("Drabbles", 0, 1000), ("One-shots", 1000, 10_000), ("Novellas", 10_000, 50_000),
               ("Novels", 50_000, 150_000), ("Epics", 150_000, 10**12)]
    S["buckets"] = [(name, sum(lo <= w < hi for w in wc)) for name, lo, hi in buckets]

    S["archetype"] = archetype(S)

    # ---- fields from the extended export (userscript); every card below checks they exist
    def present(k):
        return any(f.get(k) not in (None, "", []) for f in fics)

    S["rereads"] = sorted([f for f in fics if (f.get("visited_count") or 0) > 1],
                          key=lambda f: (-int(f["visited_count"]), f["date"]))
    S["total_visits"] = sum(int(f.get("visited_count") or 1) for f in fics)
    S["categories"] = Counter(c.strip() for f in fics for c in (f.get("category") or "").split(",") if c.strip())
    S["warnings"] = Counter(w for f in fics for w in f.get("warnings") or [])
    S["has_completion"] = any(f.get("is_complete") is not None for f in fics)
    S["wip"] = sum(f.get("is_complete") is False for f in fics)
    S["updates"] = sum(bool(f.get("update_available")) for f in fics)
    dated = []
    for f in fics:
        try:
            dated.append((datetime.strptime(f.get("last_updated") or "", "%d %b %Y").date(), f))
        except ValueError:
            pass
    S["oldest"] = min(dated, key=lambda x: x[0]) if dated else None
    hit = [f for f in fics if (f.get("hits") or 0) > 0]
    S["hidden_gem"] = min(hit, key=lambda f: f["hits"]) if hit else None
    S["crowd_fave"] = max(fics, key=lambda f: f.get("kudos") or 0) if present("kudos") else None
    S["kudos_total"] = sum(f.get("kudos") or 0 for f in fics)
    # deleted works come from the second file the userscript saves (None = file not given)
    S["deleted"] = None
    if deleted is not None:
        months = Counter()
        for x in deleted:
            try:
                dd = datetime.strptime(x["last_visited_date"].strip(), "%d %b %Y").date()
            except (KeyError, ValueError, AttributeError):
                continue
            if dd.year == year:
                months[dd.month] += 1
        S["deleted"] = months
    return S


def archetype(S):
    n = S["n"]
    tf, tc = S["fandoms"].most_common(1)[0]
    share = tc / n
    langs = S["langs"].most_common(2)
    if share >= 0.6:
        return ("The Devotee", f"{share:.0%} of everything you opened was {tf}.")
    if S["median_words"] >= 40_000:
        return ("The Marathoner", "You don't read fics, you move into them. Your typical read was a full novel.")
    if len(langs) > 1 and langs[1][1] / n >= 0.15:
        return ("The Polyglot", f"You read across languages, mostly {langs[0][0]} and {langs[1][0]}.")
    if S["n_fandoms"] >= 25 and share < 0.35:
        return ("The Multiverse Hopper", f"{S['n_fandoms']} fandoms in one year. No canon can hold you.")
    if S["median_words"] <= 4000:
        return ("The Snack Reader", "Bite-sized stories, by the hundreds. Efficient. Respectable.")
    return ("The Archivist", "A little of everything, carefully catalogued. The Archive is lucky to have you.")


# ---------------------------------------------------------------- cards
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
DAYS_FULL = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def fmt(n):
    return f"{n:,}"


def card_numbers(S):
    th = THEMES["paper"]
    img = flat(PAPER)
    d = ImageDraw.Draw(img)
    y = title(d, 170, "The big numbers", "This year you opened", th, size=72)
    text(d, MX - 8, y, fmt(S["n"]), 250, RED)
    text(d, MX, y + 220, "WORKS", 54, INK)
    y += 330
    d.line((MX, y, W - MX, y), fill=INK, width=4)
    y += 50
    size, _ = fit(fmt(S["words"]), CW, 170, 80)
    text(d, MX - 6, y, fmt(S["words"]), size, INK)
    y += size * 0.9
    text(d, MX, y, "WORDS", 54, INK)
    y += 90
    hrs = S["hours"]
    pill(d, MX, y, f"≈ {S['novels']:.0f} novels", 36, INK, WHITE)
    pill(d, MX + 330, y, f"≈ {hrs:,.0f} hours of reading", 36, RED, WHITE)
    y += 100
    y = block(d, MX, y, words_comment(S["words"]), 40, MUTE_D)
    # longest fic box
    y = max(y + 50, 1270)
    d.rounded_rectangle((MX, y, W - MX, 1630), radius=28, fill=INK)
    lf = S["longest"][0]
    text(d, MX + 40, y + 40, "LONGEST JOURNEY", 28, PINK)
    end, _ = fit_block(d, MX + 40, y + 90, lf.get("title", ""), CW - 80, 54, 34, WHITE, max_lines=2)
    text(d, MX + 40, end + 18, f"{fmt(int(lf.get('words') or 0))} words", 44, PINK)
    return ticket(img, "Total", th, S["year"], RED, key=str(S["words"]))


def card_calendar(S):
    th = THEMES["ink"]
    img = flat(INK)
    d = ImageDraw.Draw(img)
    y = title(d, 170, "The daily pulse", f"{S['active_days']} days in the Archive", th, size=76, max_lines=2)
    year = S["year"]
    nz = sorted(v for v in S["daily"].values())
    qs = [nz[int(len(nz) * q)] for q in (0.25, 0.5, 0.75, 0.92)] if nz else [1, 2, 3, 4]
    shades = [(110, 24, 24), (153, 0, 0), (214, 40, 40), (255, 120, 120), (255, 205, 205)]

    def shade(v):
        if not v:
            return (44, 40, 40)
        for i, q in enumerate(qs):
            if v <= q:
                return shades[i]
        return shades[-1]

    gap_x, cols = 36, 3
    mw = (CW - gap_x * (cols - 1)) / cols
    cell = mw / 7
    y0 = y + 10
    bh = 44 + cell * 6 + 18
    for m in range(12):
        bx = MX + (m % cols) * (mw + gap_x)
        by = y0 + (m // cols) * bh
        text(d, bx, by, MONTHS[m].upper(), 28, WHITE if S["monthly"].get(m + 1) else MUTE_L)
        first = date(year, m + 1, 1)
        dd = first
        while dd.month == m + 1:
            row = (dd.day + first.weekday() - 1) // 7
            cx = bx + dd.weekday() * cell
            cy = by + 44 + row * cell
            d.rounded_rectangle((cx + 2, cy + 2, cx + cell - 3, cy + cell - 3), radius=5,
                                fill=shade(S["daily"].get(dd, 0)))
            dd += timedelta(days=1)
    y = y0 + 4 * bh + 10
    bd, bc = S["busiest"]
    stats = [(f"{S['streak']}", "day streak"), (f"{bc}", f"works on {bd:%d %b}"),
             (f"{S['n'] / max(S['active_days'], 1):.1f}", "per active day")]
    sw = CW / 3
    for i, (v, lbl) in enumerate(stats):
        text(d, MX + i * sw, y, v, 76, PINK)
        block(d, MX + i * sw, y + 84, lbl, 26, MUTE_L, max_w=sw - 20, max_lines=2)
    return ticket(img, "Daily activity", th, S["year"], RED, key=str(S["active_days"]))


def card_rhythm(S):
    th = THEMES["paper"]
    img = flat(PAPER)
    d = ImageDraw.Draw(img)
    wd = S["weekday"]
    topd = max(range(7), key=lambda i: wd.get(i, 0))
    kind = "weekend" if topd >= 5 else "weekday"
    y = title(d, 170, "Your rhythm", f"You're a {DAYS_FULL[topd]} reader", th, size=84, max_lines=2)
    block(d, MX, y, f"A true {kind} creature: {DAYS_FULL[topd]}s brought {wd.get(topd, 0)} works.", 36, MUTE_D)
    # weekday columns
    base, hmax = 1010, 470
    mx = max(wd.values()) or 1
    bw = CW / 7
    for i in range(7):
        v = wd.get(i, 0)
        h = max(8, hmax * v / mx)
        x = MX + i * bw
        col = RED if i == topd else INK
        d.rounded_rectangle((x + 10, base - h, x + bw - 10, base), radius=18, fill=col)
        text(d, x + bw / 2, base - h - 46, str(v), 30, col, "m")
        text(d, x + bw / 2, base + 22, DAYS[i].upper(), 28, INK, "m")
    # monthly sparkline
    y = 1150
    text(d, MX, y, "MONTH BY MONTH", 30, RED)
    mo = S["monthly"]
    pk = max(range(1, 13), key=lambda m: mo.get(m, 0))
    text(d, W - MX, y, f"Peak: {MONTHS[pk - 1]} · {mo.get(pk, 0)} works", 30, INK, "r")
    base, hmax = 1560, 330
    mm = max(mo.values()) or 1
    bw = CW / 12
    for m in range(1, 13):
        v = mo.get(m, 0)
        h = max(6, hmax * v / mm)
        x = MX + (m - 1) * bw
        d.rectangle((x + 6, base - h, x + bw - 6, base), fill=RED if m == pk else (200, 186, 170))
        text(d, x + bw / 2, base + 18, MONTHS[m - 1][0], 26, INK, "m")
    return ticket(img, "By weekday", th, S["year"], INK, key=DAYS[topd])


# (background, text). The first is the most frequent fandom; the other 11 cover every other fandom a year
# can have (12 months, so at most 11 others), so no two fandoms share a colour.
ERA_COLORS = [
    (WHITE, RED),
    (PINK, INK), ((255, 214, 170), INK), ((60, 8, 8), WHITE),  # pink, peach, dark red
    ((255, 236, 140), INK),   # butter
    ((170, 230, 200), INK),   # mint
    ((170, 210, 255), INK),   # sky
    ((205, 185, 255), INK),   # lavender
    ((255, 120, 80), INK),    # coral
    ((255, 185, 220), INK),   # rose
    ((240, 170, 40), INK),    # amber
    ((20, 80, 80), WHITE),    # dark teal
]


def card_eras(S):
    th = THEMES["red"]
    img = gradient([RED, DEEP], angle=90)
    d = ImageDraw.Draw(img)
    eras = S["eras"]
    ms = sorted(eras)
    first, last = eras[ms[0]][0], eras[ms[-1]][0]
    head = (f"Your {first} era never ended" if first == last
            else f"From your {first} era to your {last} era")
    y = title(d, 170, "Your eras", head, th, size=64, max_lines=3)
    # the fandom that tops the most months gets the white pill; the others share the rest in order of appearance
    top = Counter(eras[m][0] for m in ms).most_common(1)[0][0]
    palette = {top: ERA_COLORS[0]}
    for m in ms:
        f = eras[m][0]
        if f not in palette:
            palette[f] = ERA_COLORS[1 + (len(palette) - 1) % (len(ERA_COLORS) - 1)]
    row = min(92, (1630 - y) / max(len(ms), 1))
    prev = None
    for i, m in enumerate(ms):
        ry = y + i * row
        f, c = eras[m]
        text(d, MX, ry + 14, MONTHS[m - 1].upper(), 34, PINK if f != prev else (230, 160, 160))
        bg, fg = palette[f]
        pill(d, MX + 120, ry + 4, f, 32, bg, fg, max_w=CW - 260)
        text(d, W - MX, ry + 14, str(c), 34, WHITE, "r")
        prev = f
    return ticket(img, "Top fandom by month", th, S["year"], INK, key=first + last)


def card_fandoms(S):
    th = THEMES["ink"]
    img = flat(INK)
    d = ImageDraw.Draw(img)
    tops = S["fandoms"].most_common(5)
    y = title(d, 170, "Fandom universe", f"{S['n_fandoms']} fandoms. These ruled.", th, size=80, max_lines=2)
    mx = tops[0][1]
    y += 20
    step = min(250, (1640 - y) / 5)
    for i, (f, c) in enumerate(tops):
        bw = max(170, CW * c / mx)
        col = [RED, (190, 30, 30), (214, 70, 70), (230, 110, 110), (240, 150, 150)][i]
        d.rectangle((0, y + 58, MX + bw, y + 58 + step - 96), fill=col)
        text(d, MX, y, f"#{i + 1}", 40, PINK)
        fit_block(d, MX + 90, y, f, CW - 90, 44, 26, WHITE, max_lines=1)
        text(d, MX + bw - 24, y + 58 + (step - 96) / 2 - 22, f"{c}", 48, WHITE, "r")
        y += step
    share = tops[0][1] / S["n"]
    text(d, MX, 1600, f"{tops[0][0]} = {share:.0%} of your year", 28, MUTE_L)
    return ticket(img, "Top fandoms", th, S["year"], RED, key=tops[0][0])


def card_ships(S):
    th = THEMES["paper"]
    img = flat(PAPER)
    d = ImageDraw.Draw(img)
    ships = S["ships"].most_common(5)
    text(d, MX, 214, "SHIPS", 150, RED)
    # decorative rule with squares (from the v1 template)
    d.line((0, 400, W, 400), fill=RED, width=8)
    for x in (MX + 540, MX + 620):
        d.rounded_rectangle((x, 380, x + 40, 420), radius=6, fill=RED)
    y = 470
    if ships:
        a, b, sep = split_ship(ships[0][0])
        y, _ = fit_block(d, MX, y, a, CW, 92, 44, INK, max_lines=2)
        if b:
            text(d, MX, y + 4, "×" if sep == "&" else "/", 120, RED)
            y, _ = fit_block(d, MX + 100, y + 20, b, CW - 100, 92, 44, INK, max_lines=2)
        text(d, MX, y + 24, f"{ships[0][1]} works together", 34, MUTE_D)
        y += 100
        for i, (s, c) in enumerate(ships[1:], start=2):
            text(d, MX, y, f"{i}", 40, RED)
            fit_block(d, MX + 60, y, s, CW - 160, 40, 26, INK, max_lines=1)
            text(d, W - MX, y, str(c), 40, INK, "r")
            y += 68
    y = max(y + 40, 1270)
    text(d, MX, y, "& YOU'VE BEEN OBSESSED WITH", 30, RED)
    x, y = MX, y + 60
    for ch, c in S["chars"].most_common(6):
        w = tw(_clean(ch), 34) + 2 * 21
        if x + w > W - MX:
            x, y = MX, y + 72
            if y > 1560:
                break
        pw, _ = pill(d, x, y, ch, 34, INK if x == MX and y < 1400 else RED, WHITE, max_w=CW)
        x += pw + 14
    return ticket(img, "Top ships", th, S["year"], RED, key=ships[0][0] if ships else "")


def card_authors(S):
    th = THEMES["red"]
    img = flat(RED)
    d = ImageDraw.Draw(img)
    # staircase motif (from the v1 template)
    d.rectangle((W - 300, 1080, W, PERF_Y), fill=DEEP)
    d.rectangle((W - 560, 1300, W, PERF_Y), fill=DEEP)
    y = title(d, 170, "Your people", "You can thank your most visited authors", th, size=72, max_lines=3)
    y += 20
    for i, (a, c) in enumerate(S["authors"].most_common(5)):
        cy = y + i * 150
        d.ellipse((MX, cy, MX + 100, cy + 100), fill=WHITE)
        text(d, MX + 50, cy + 30, str(i + 1), 50, RED, "m")
        fit_block(d, MX + 130, cy + 8, a, CW - 130, 54, 30, WHITE, max_lines=1)
        text(d, MX + 130, cy + 70, f"{c} works opened", 28, (245, 200, 200))
    y = max(y + 5 * 150 + 20, 1430)
    block(d, MX, y, "If only you could leave multiple kudos. Maybe leave a comment instead?", 34, WHITE, max_lines=2)
    if S["anon"]:
        block(d, MX, y + 100, f"+ {S['anon']} works by anonymous & orphaned authors. Thank you, anons.", 26,
              (245, 200, 200), max_lines=2)
    return ticket(img, "Top authors", th, S["year"], INK, key=str(len(S["authors"])))


def card_tags(S):
    th = THEMES["paper"]
    img = flat(PAPER)
    d = ImageDraw.Draw(img)
    tags = S["tags"].most_common(12)
    y = title(d, 220, "", "Seems like you quite enjoy", th, size=68, max_lines=2)
    if tags:
        mx, mn = tags[0][1], tags[-1][1]
        x, line_h = MX, 0
        for i, (t, c) in enumerate(tags):
            size = int(30 + 26 * ((c - mn) / (mx - mn) if mx > mn else 1))
            w = tw(_clean(t), size) + 2 * int(size * 0.62)
            if x + w > W - MX and x > MX:
                x, y = MX, y + line_h + 14
            if y > 1000:
                break
            bg, fg = (RED, WHITE) if i == 0 else (INK, WHITE) if i < 4 else ((225, 214, 200), INK)
            pw, ph = pill(d, x, y, t, size, bg, fg, max_w=CW)
            line_h = max(line_h, ph) if x > MX else ph
            x += pw + 12
        y += line_h + 24
        block(d, MX, y, trope_comment(tags[0][0]), 36, MUTE_D)
    # rating split
    y = 1160
    text(d, MX, y, "MOST OF THEM ARE RATED", 30, RED)
    y += 56
    order = [r for r in RATING_COL if S["ratings"].get(r)]
    x = MX
    for r in order:
        w = CW * S["ratings"][r] / S["n"]
        d.rectangle((x, y, x + w, y + 64), fill=RATING_COL[r])
        x += w
    y += 96
    for r in sorted(order, key=lambda r: -S["ratings"][r]):
        d.rounded_rectangle((MX, y + 2, MX + 30, y + 32), radius=6, fill=RATING_COL[r])
        text(d, MX + 46, y + 2, f"{RATING_SHORT[r]}  {S['ratings'][r] / S['n']:.0%}", 30, INK)
        tt = S["rating_tags"][r].most_common(1)
        if tt:
            text(d, W - MX, y + 4, ellipsize(clean_tag(tt[0][0]), 26, 470), 26, MUTE_D, "r")
        y += 52
    return ticket(img, "Top tags", th, S["year"], INK, key=tags[0][0] if tags else "")


def card_shelf(S):
    th = THEMES["ink"]
    img = flat(INK)
    d = ImageDraw.Draw(img)
    y = title(d, 170, "Your bookshelf", "Short or epic? Your reads, by length", th, size=68, max_lines=2)
    b = S["buckets"]
    mx = max(c for _, c in b) or 1
    base = 1010
    bw, gap = 150, (CW - 5 * 150) / 4
    spine = [(214, 40, 40), (240, 232, 220), RED, (255, 140, 140), (120, 20, 20)]
    for i, (name, c) in enumerate(b):
        h = max(270, 560 * c / mx)
        x = MX + i * (bw + gap)
        d.rounded_rectangle((x, base - h, x + bw, base), radius=10, fill=spine[i])
        fg = INK if spine[i][0] > 200 and spine[i][1] > 120 else WHITE
        d.rectangle((x, base - h + 26, x + bw, base - h + 34), fill=fg)
        lbl = Image.new("RGBA", (int(h) - 60, bw), (0, 0, 0, 0))
        ld = ImageDraw.Draw(lbl)
        text(ld, 12, bw / 2 - 16, name.upper(), 32, fg)
        lbl = lbl.rotate(90, expand=True)
        img.paste(lbl, (int(x), int(base - h + 50)), lbl)
        text(d, x + bw / 2, base - h - 54, str(c), 40, PINK, "m")
    d.rectangle((MX - 30, base, W - MX + 30, base + 18), fill=(90, 70, 60))
    y = base + 80
    text(d, MX, y, "THE LONGEST ONES", 30, PINK)
    y += 54
    for f in S["longest"]:
        fit_block(d, MX, y, f.get("title", ""), CW - 230, 36, 24, WHITE, max_lines=1)
        text(d, W - MX, y, f"{int(f.get('words') or 0) / 1000:,.0f}k", 36, PINK, "r")
        y += 64
    y += 30
    text(d, MX, y, "READ IN", 30, PINK)
    x, y = MX, y + 50
    for lang, c in S["langs"].most_common(3):
        pw, _ = pill(d, x, y, f"{lang} · {c}", 28, (50, 44, 44), WHITE, max_w=CW - (x - MX))
        x += pw + 12
    return ticket(img, "Work length", th, S["year"], RED, key=str(S["median_words"]))


def star(d, cx, cy, r, fill, points=4, inner=0.22):
    pts = []
    for i in range(points * 2):
        a = np.pi / points * i - np.pi / 2
        rr = r if i % 2 == 0 else r * inner
        pts.append((cx + rr * np.cos(a), cy + rr * np.sin(a)))
    d.polygon(pts, fill=fill)


def card_type(S):
    th = THEMES["red"]
    img = gradient([(40, 4, 4), DEEP, RED, (200, 40, 40)], angle=60)
    d = ImageDraw.Draw(img)
    # orbit motif (from the v1 template)
    for r in (300, 420, 540):
        d.ellipse((W - 250 - r, 520 - r, W - 250 + r, 520 + r), outline=(190, 60, 60), width=5)
    star(d, W - 250, 520, 90, PINK)
    star(d, W - 520, 300, 40, WHITE)
    d.ellipse((W - 700, 760, W - 640, 820), fill=WHITE)
    name, desc = S["archetype"]
    y, _ = fit_block(d, MX, 860, name, CW, 120, 64, WHITE, max_lines=2, lh=0.98)
    y = block(d, MX, y + 30, desc, 38, (250, 215, 215), max_lines=4)
    # badges
    bd, bc = S["busiest"]
    mo = S["monthly"]
    pk = max(range(1, 13), key=lambda m: mo.get(m, 0))
    badges = [(f"{S['streak']}", "day streak"), (MONTHS[pk - 1], "peak month"), (f"{bc}", "in one day")]
    bw = CW / 3
    by = 1360
    for i, (v, lbl) in enumerate(badges):
        cx = MX + bw * i + bw / 2
        d.ellipse((cx - 110, by, cx + 110, by + 220), fill=[WHITE, INK, PINK][i])
        fg = [RED, WHITE, INK][i]
        size, _ = fit(v, 170, 86, 40)
        text(d, cx, by + 110 - size * 0.4, v, size, fg, "m")
        text(d, cx, by + 240, lbl.upper(), 24, WHITE, "m")
    return ticket(img, "Reader type", th, S["year"], INK, key=name)


def card_summary(S):
    th = THEMES["paper"]
    img = flat(PAPER)
    d = ImageDraw.Draw(img)
    fit_block(d, MX, 220, S["archetype"][0], CW, 96, 56, INK, max_lines=1)
    cells = [
        ("WORKS", fmt(S["n"])), ("WORDS", f"{S['words'] / 1e6:.1f}M" if S["words"] >= 1e6 else fmt(S["words"])),
        ("TOP FANDOM", S["fandoms"].most_common(1)[0][0]),
        ("TOP SHIP", S["ships"].most_common(1)[0][0] if S["ships"] else "-"),
        ("TOP AUTHOR", S["authors"].most_common(1)[0][0] if S["authors"] else "-"),
        ("TOP TAG", S["tags"].most_common(1)[0][0] if S["tags"] else "-"),
        ("TOP RATING", RATING_SHORT.get(S["ratings"].most_common(1)[0][0], "-")),
        ("BEST STREAK", f"{S['streak']} days"),
    ]
    gx, gy = MX, 370
    cw, ch = (CW - 24) / 2, 290
    for i, (k, v) in enumerate(cells):
        x = gx + (i % 2) * (cw + 24)
        y = gy + (i // 2) * (ch + 24)
        dark = i in (0, 3, 4, 7)
        bg = INK if dark else (RED if i in (1, 6) else WHITE)
        fg = WHITE if bg != WHITE else INK
        d.rounded_rectangle((x, y, x + cw, y + ch), radius=28, fill=bg)
        text(d, x + 32, y + 32, k, 26, PINK if bg == INK else (WHITE if bg == RED else RED))
        start = 88 if i < 2 else 46
        fit_block(d, x + 32, y + 92, v, cw - 64, start, 26, fg, max_lines=4 if i >= 2 else 1, lh=1.05)
    return ticket(img, "Summary", th, S["year"], RED, key="summary")


# ---------------------------------------------------------------- cards from the extended (V1) fields
def card_rereads(S):
    """On repeat: the works you opened again and again (visited_count)."""
    th = THEMES["red"]
    img = gradient([RED, (120, 0, 0)], angle=90)
    d = ImageDraw.Draw(img)
    rr = S["rereads"]
    y = title(d, 170, "On repeat", "Some fics you just can't leave alone", th, size=72, max_lines=2)
    top_f = rr[0]
    text(d, MX - 8, y + 10, f"{int(top_f['visited_count'])}×", 230, WHITE)
    y += 250
    y, _ = fit_block(d, MX, y, top_f.get("title", ""), CW, 60, 36, WHITE, max_lines=2)
    text(d, MX, y + 14, "by " + ", ".join(top_f.get("authors") or ["Anonymous"]), 30, (245, 200, 200))
    y += 110
    d.line((MX, y, W - MX, y), fill=(200, 80, 80), width=3)
    y += 40
    for f in rr[1:5]:
        text(d, MX, y, f"{int(f['visited_count'])}×", 44, PINK)
        fit_block(d, MX + 140, y + 4, f.get("title", ""), CW - 140, 38, 26, WHITE, max_lines=1)
        y += 82
    block(d, MX, max(y + 30, 1500), f"{len(rr)} works reread · {S['total_visits']:,} visits in total", 30,
          (245, 200, 200), max_lines=2)
    return ticket(img, "Most visted", th, S["year"], INK, key=top_f.get("title", ""))


CATEGORY_LINES = {"M/M": "Mostly M/M.", "F/F": "Mostly F/F.", "F/M": "Mostly F/M.",
                  "Gen": "Mostly Gen. Who needs romance?", "Multi": "Mostly Multi. Why choose?",
                  "Other": "Mostly Other. Defying categories."}


def card_fineprint(S):
    """Categories, archive warnings and how many works were still in progress."""
    th = THEMES["paper"]
    img = flat(PAPER)
    d = ImageDraw.Draw(img)
    cats = S["categories"].most_common(6)
    total = sum(c for _, c in cats) or 1
    head = CATEGORY_LINES.get(cats[0][0], f"Mostly {cats[0][0]}.") if cats else "Read the fine print"
    y = title(d, 170, "The fine print", head, th, size=80, max_lines=2)
    y += 10
    for i, (c, n) in enumerate(cats):
        share = n / total
        text(d, MX, y + 8, c, 36, INK)
        bx = MX + 170
        bw = (CW - 170 - 110) * share
        d.rounded_rectangle((bx, y, bx + max(bw, 12), y + 48), radius=10, fill=RED if i == 0 else INK)
        text(d, W - MX, y + 8, f"{share:.0%}", 36, RED if i == 0 else INK, "r")
        y += 72
    y += 40
    if S["warnings"]:
        text(d, MX, y, "ARCHIVE WARNINGS", 30, RED)
        y += 54
        for w_, n in S["warnings"].most_common(4):
            fit_block(d, MX, y, w_, CW - 120, 32, 24, INK, max_lines=1)
            text(d, W - MX, y, str(n), 32, MUTE_D, "r")
            y += 52
    if S["has_completion"]:
        y = max(y + 40, 1330)
        wip = S["wip"] / S["n"]
        d.rounded_rectangle((MX, y, W - MX, 1630), radius=28, fill=INK)
        text(d, MX + 40, y + 40, f"{1 - wip:.0%}", 96, PINK)
        text(d, MX + 40, y + 150, "COMPLETE", 26, MUTE_L)
        text(d, MX + 360, y + 40, f"{S['wip']}", 96, WHITE)
        text(d, MX + 360, y + 150, "WORKS IN PROGRESS", 26, MUTE_L)
        note = "You like to live dangerously." if wip > 0.3 else "You like a story with an ending."
        block(d, MX + 40, y + 210, note, 30, WHITE, max_w=CW - 80, max_lines=2)
    return ticket(img, "Categories & warnings", th, S["year"], RED, key=head)


def card_archive(S):
    """Archival finds: oldest work visited, hidden gem (fewest hits), crowd favourite (most kudos)."""
    th = THEMES["ink"]
    img = flat(INK)
    d = ImageDraw.Draw(img)
    y = title(d, 170, "Archival finds", "Treasures from the stacks", th, size=80, max_lines=2)
    finds = []
    if S["oldest"]:
        dt, f = S["oldest"]
        finds.append(("OLDEST WORK VISITED", f"{dt:%b %Y}", f, "Last updated before most of the Archive."))
    if S["hidden_gem"]:
        f = S["hidden_gem"]
        finds.append(("HIDDEN GEM", f"{f['hits']:,} hits", f, "You found it before everyone else."))
    if S["crowd_fave"]:
        f = S["crowd_fave"]
        finds.append(("CROWD FAVOURITE", f"{f.get('kudos') or 0:,} kudos", f, "You and everyone else."))
    box_h = 330
    for i, (k, v, f, note) in enumerate(finds):
        by = y + 10 + i * (box_h + 26)
        d.rounded_rectangle((MX, by, W - MX, by + box_h), radius=28, fill=(40, 34, 34))
        text(d, MX + 40, by + 36, k, 26, PINK)
        text(d, MX + 40, by + 84, v, 72, WHITE)
        fit_block(d, MX + 40, by + 178, f.get("title", ""), CW - 80, 40, 28, WHITE, max_lines=1)
        text(d, MX + 40, by + 250, note, 28, MUTE_L)
    if S["updates"]:
        pill(d, MX, 1560, f"{S['updates']} fics have updates waiting for you", 32, RED, WHITE, max_w=CW)
    return ticket(img, "Notable works", th, S["year"], RED, key=str(len(finds)))


def card_ghosts(S):
    """Ghost reading history: works deleted after you read them, per month."""
    th = THEMES["ink"]
    img = gradient([INK, (40, 10, 14)], angle=90)
    d = ImageDraw.Draw(img)
    mo = S["deleted"]
    n = sum(mo.values())
    head = f"{n} works vanished from the Archive" if n else "Your archive is pristine"
    y = title(d, 170, "Ghost reading history", head, th, size=76, max_lines=2)
    if n:
        worst = max(range(1, 13), key=lambda m: mo.get(m, 0))
        block(d, MX, y, f"The most tragic loss: {MONTHS[worst - 1]}, when {mo[worst]} works disappeared.",
              36, MUTE_L, max_lines=2)
    else:
        worst = None
        block(d, MX, y, "Good news! You haven't lost a single work this year.", 36, MUTE_L, max_lines=2)
    base, hmax, bw = 1450, 640, CW / 12
    mx = max(mo.values()) if n else 1
    for m in range(1, 13):
        v = mo.get(m, 0)
        x = MX + (m - 1) * bw
        h = hmax * v / mx if v else 0
        if m == worst:
            d.rounded_rectangle((x + 8, base - h, x + bw - 8, base), radius=12, fill=PINK)
        elif v:
            d.rounded_rectangle((x + 8, base - h, x + bw - 8, base), radius=12, outline=MUTE_L, width=4)
        else:
            d.line((x + 12, base - 2, x + bw - 12, base - 2), fill=(70, 60, 60), width=4)
        if v:
            text(d, x + bw / 2, base - h - 44, str(v), 30, PINK if m == worst else MUTE_L, "m")
        text(d, x + bw / 2, base + 20, MONTHS[m - 1][0], 26, MUTE_L, "m")
    block(d, MX, 1560, "Deleted works only show the day you last visited them, so this is when you lost them.",
          24, (150, 140, 135), max_lines=2)
    return ticket(img, "Deleted works", th, S["year"], RED, key=str(n))


# ---------------------------------------------------------------- card registry
# The order here is the order of the story. Each entry is (card function, test on the stats): a card is
# only drawn when its test passes, so older exports without the extra fields still give a full Wrapped.
# To make your own Wrapped: reorder, delete or add entries. A card function takes the stats dict from
# analyze() and returns ticket(img, label, theme, year, backdrop_color).
CARDS = [
    (card_numbers, lambda S: True),
    (card_calendar, lambda S: True),
    (card_rhythm, lambda S: True),
    (card_eras, lambda S: bool(S["eras"])),
    (card_fandoms, lambda S: bool(S["fandoms"])),
    (card_ships, lambda S: bool(S["ships"])),
    (card_authors, lambda S: bool(S["authors"])),
    (card_rereads, lambda S: bool(S["rereads"])),
    (card_tags, lambda S: bool(S["tags"])),
    (card_fineprint, lambda S: bool(S["categories"]) or S["has_completion"]),
    (card_shelf, lambda S: True),
    (card_archive, lambda S: bool(S["oldest"] or S["hidden_gem"] or S["crowd_fave"])),
    (card_ghosts, lambda S: S["deleted"] is not None),
    (card_type, lambda S: True),
    (card_summary, lambda S: True),
]


def render_all(S, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    for old in os.listdir(out_dir):  # stale cards from an earlier run with more cards
        if old.startswith("ao3_wrapped_") and old.endswith(".png"):
            os.remove(os.path.join(out_dir, old))
    cards = [fn for fn, wanted in CARDS if wanted(S)]
    paths = []
    for i, fn in enumerate(cards, start=1):
        t = fn(S)
        img = finish(t["img"], i, len(cards), t["label"], t["theme"], t["year"], t["backdrop"], t["key"])
        p = os.path.join(out_dir, f"ao3_wrapped_{i:02d}.png")
        img.save(p, optimize=True)
        paths.append(p)
    # all in one, 8 per row
    cols = 8
    rows = -(-len(paths) // cols)
    tw_, th_ = W // 4, H // 4
    sheet = Image.new("RGB", (cols * tw_ + (cols + 1) * 20, rows * th_ + (rows + 1) * 20), (30, 26, 26))
    for i, p in enumerate(paths):
        im = Image.open(p).resize((tw_, th_), Image.LANCZOS)
        sheet.paste(im, (20 + (i % cols) * (tw_ + 20), 20 + (i // cols) * (th_ + 20)))
    sheet.save(os.path.join(out_dir, "all_in_one.png"))
    return paths


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Render AO3 Wrapped story cards from a userscript export.")
    ap.add_argument("data", help="the JSON file the userscript saved, e.g. ao3_wrapped_2026_readings.json")
    ap.add_argument("--deleted", help="the *_deleted.json file (found automatically when it sits next to data)")
    ap.add_argument("--year", type=int)
    ap.add_argument("--out", default="preview")
    ap.add_argument("--fonts", help="folder with LeagueSpartan-Bold.ttf and a Noto Sans CJK Bold font")
    a = ap.parse_args()
    if a.fonts:
        set_font_dir(a.fonts)
    deleted_path = a.deleted or (os.path.splitext(a.data)[0] + "_deleted.json")
    deleted_data = None
    if os.path.exists(deleted_path):
        with open(deleted_path, encoding="utf-8") as fh:
            deleted_data = json.load(fh)
    with open(a.data, encoding="utf-8") as fh:
        stats = analyze(json.load(fh), a.year, deleted=deleted_data)
    for p in render_all(stats, a.out):
        print(p)
