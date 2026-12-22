#!/usr/bin/env python3
"""Build the 'made of contribution squares' GitHub profile cards.

Reads config.json, pulls live numbers from the GitHub GraphQL API
(needs GH_TOKEN or GITHUB_TOKEN), and writes animated SVG cards to
generated/dark/ and generated/light/.

    python scripts/build.py           # live data
    python scripts/build.py --demo    # fake data, no network (for previews)
"""
import datetime as dt
import io
import json
import os
import random
import sys
import urllib.request
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "generated"
W = 840  # card width (GitHub README column is ~830px)
FONT = "ui-monospace,'JetBrains Mono',SFMono-Regular,Menlo,Consolas,monospace"

THEMES = {
    "dark": {
        "bg": "#0a0a0b", "border": "#1d1d20", "text": "#ededed", "muted": "#7d8590",
        "dim": "#3a3a3f", "red": "#ff2b3a",
        "ramp": ["#161618", "#4a0d12", "#8a1019", "#cf1424", "#ff2b3a"],
    },
    "light": {
        "bg": "#ffffff", "border": "#e4e4e7", "text": "#1f2328", "muted": "#656d76",
        "dim": "#d4d4d8", "red": "#d4121f",
        "ramp": ["#f1f1f3", "#fbc4c8", "#f27983", "#dc2635", "#9b0a15"],
    },
}

# ---------------------------------------------------------------- pixel font
GLYPHS = {
    "A": ".###.|#...#|#...#|#####|#...#|#...#|#...#", "B": "####.|#...#|#...#|####.|#...#|#...#|####.",
    "C": ".####|#....|#....|#....|#....|#....|.####", "D": "####.|#...#|#...#|#...#|#...#|#...#|####.",
    "E": "#####|#....|#....|####.|#....|#....|#####", "F": "#####|#....|#....|####.|#....|#....|#....",
    "G": ".####|#....|#....|#.###|#...#|#...#|.####", "H": "#...#|#...#|#...#|#####|#...#|#...#|#...#",
    "I": "#####|..#..|..#..|..#..|..#..|..#..|#####", "J": "..###|...#.|...#.|...#.|...#.|#..#.|.##..",
    "K": "#...#|#..#.|#.#..|##...|#.#..|#..#.|#...#", "L": "#....|#....|#....|#....|#....|#....|#####",
    "M": "#...#|##.##|#.#.#|#.#.#|#...#|#...#|#...#", "N": "#...#|##..#|#.#.#|#..##|#...#|#...#|#...#",
    "O": ".###.|#...#|#...#|#...#|#...#|#...#|.###.", "P": "####.|#...#|#...#|####.|#....|#....|#....",
    "Q": ".###.|#...#|#...#|#...#|#.#.#|#..#.|.##.#", "R": "####.|#...#|#...#|####.|#.#..|#..#.|#...#",
    "S": ".####|#....|#....|.###.|....#|....#|####.", "T": "#####|..#..|..#..|..#..|..#..|..#..|..#..",
    "U": "#...#|#...#|#...#|#...#|#...#|#...#|.###.", "V": "#...#|#...#|#...#|#...#|#...#|.#.#.|..#..",
    "W": "#...#|#...#|#...#|#.#.#|#.#.#|##.##|#...#", "X": "#...#|#...#|.#.#.|..#..|.#.#.|#...#|#...#",
    "Y": "#...#|#...#|.#.#.|..#..|..#..|..#..|..#..", "Z": "#####|....#|...#.|..#..|.#...|#....|#####",
    "-": ".....|.....|.....|#####|.....|.....|.....", " ": "...|...|...|...|...|...|...",
}


def pixel_text_cells(text):
    """Return (cells, cols) where cells is a list of (col,row) for lit pixels."""
    cells, x = [], 0
    for ch in text.upper():
        rows = GLYPHS.get(ch, GLYPHS[" "]).split("|")
        for r, line in enumerate(rows):
            for c, v in enumerate(line):
                if v == "#":
                    cells.append((x + c, r))
        x += len(rows[0]) + 1
    return cells, x - 1


# ---------------------------------------------------------------- svg helpers
def svg_open(h, t, extra_css=""):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{h}" viewBox="0 0 {W} {h}">
<style>
text{{font-family:{FONT};}}
.pop{{transform-box:fill-box;transform-origin:center;animation:pop .45s cubic-bezier(.2,1.4,.4,1) backwards;}}
.fade{{animation:fade .6s ease-out backwards;}}
.grow{{transform-box:fill-box;transform-origin:bottom;animation:grow .7s ease-out backwards;}}
@keyframes pop{{from{{opacity:0;transform:scale(0)}}}}
@keyframes fade{{from{{opacity:0;transform:translateY(6px)}}}}
@keyframes grow{{from{{opacity:0;transform:scaleY(0)}}}}
@keyframes blink{{50%{{opacity:0}}}}
{extra_css}
</style>
<rect x="0.5" y="0.5" width="{W-1}" height="{h-1}" rx="10" fill="{t['bg']}" stroke="{t['border']}"/>
"""


def d(sec):
    return f'style="animation-delay:{sec:.2f}s"'


def heading(t, x, y, title, cmd, delay=0.0, extra=""):
    return (f'<g class="fade" {d(delay)}><rect x="{x}" y="{y-10}" width="10" height="10" rx="1.5" fill="{t["red"]}"/>'
            f'<text x="{x+18}" y="{y}" font-size="15" font-weight="700" fill="{t["text"]}">{escape(title)}</text>'
            f'<text x="{x+18+len(title)*9.4+10}" y="{y}" font-size="12.5" fill="{t["muted"]}">{escape(cmd)}'
            f'{(" <tspan fill=%s>%s</tspan>" % (chr(34)+t["text"]+chr(34), escape(extra))) if extra else ""}</text></g>')


def wrap(s, n):
    words, lines, cur = s.split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > n and cur:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        lines.append(cur)
    return lines


# ---------------------------------------------------------------- data
QUERY = """query($login:String!){user(login:$login){
  avatarUrl(size:400)
  followers{totalCount}
  pullRequests{totalCount}
  issues{totalCount}
  repositories(ownerAffiliations:OWNER,isFork:false,first:100,privacy:PUBLIC){totalCount nodes{
    stargazerCount languages(first:10,orderBy:{field:SIZE,direction:DESC}){edges{size node{name color}}}}}
  pinnedItems(first:4,types:REPOSITORY){nodes{... on Repository{name description
    primaryLanguage{name color} repositoryTopics(first:4){nodes{topic{name}}}}}}
  contributionsCollection{totalCommitContributions restrictedContributionsCount
    contributionCalendar{totalContributions weeks{contributionDays{date contributionCount weekday}}}}
}}"""


def fetch(username):
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        sys.exit("Set GH_TOKEN or GITHUB_TOKEN (or run with --demo).")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": username}}).encode(),
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        res = json.load(r)
    if "errors" in res:
        sys.exit(f"GitHub API error: {res['errors']}")
    u = res["data"]["user"]
    langs = {}
    for repo in u["repositories"]["nodes"]:
        for e in repo["languages"]["edges"]:
            n = e["node"]["name"]
            langs.setdefault(n, [0, e["node"]["color"] or "#888"])
            langs[n][0] += e["size"]
    cc = u["contributionsCollection"]
    days = [dd for w in cc["contributionCalendar"]["weeks"] for dd in w["contributionDays"]]
    pinned = [{
        "name": p["name"], "description": p["description"] or "",
        "language": (p["primaryLanguage"] or {}).get("name", ""),
        "language_color": (p["primaryLanguage"] or {}).get("color", "#888"),
        "topics": [t["topic"]["name"] for t in p["repositoryTopics"]["nodes"]],
    } for p in u["pinnedItems"]["nodes"] if p]
    return {
        "avatar": u["avatarUrl"],
        "stats": {
            "commits": cc["totalCommitContributions"] + cc["restrictedContributionsCount"],
            "PRs": u["pullRequests"]["totalCount"],
            "issues": u["issues"]["totalCount"],
            "stars": sum(r["stargazerCount"] for r in u["repositories"]["nodes"]),
            "repos": u["repositories"]["totalCount"],
        },
        "langs": langs,
        "days": days,
        "total": cc["contributionCalendar"]["totalContributions"],
        "pinned": pinned,
    }


def demo_data():
    rnd = random.Random(7)
    today = dt.date(2026, 12, 19)
    start = today - dt.timedelta(days=364 + (today.weekday() + 1) % 7)
    days, cur = [], start
    while cur <= today:
        busy = 0.35 + 0.5 * (cur.month >= 9)
        n = rnd.choice([0, 0, 1, 2, 3, 5, 8]) if rnd.random() < busy else 0
        if (today - cur).days < 9:
            n = max(n, 2)
        days.append({"date": cur.isoformat(), "contributionCount": n, "weekday": (cur.weekday() + 1) % 7})
        cur += dt.timedelta(days=1)
    return {
        "avatar": None,
        "stats": {"commits": 412, "PRs": 18, "issues": 9, "stars": 14, "repos": 11},
        "langs": {"JavaScript": [52000, "#f1e05a"], "Python": [31000, "#3572A5"], "HTML": [18000, "#e34c26"],
                  "CSS": [12000, "#563d7c"], "Java": [9000, "#b07219"]},
        "days": days, "total": sum(x["contributionCount"] for x in days), "pinned": [],
    }


# ---------------------------------------------------------------- portrait
def portrait_pixels(cfg, avatar_url, grid):
    from PIL import Image, ImageOps
    p = ROOT / cfg["portrait"]["image"]
    img = None
    if p.exists():
        img = Image.open(p)
    elif avatar_url and cfg["portrait"].get("use_github_avatar_if_missing", True):
        with urllib.request.urlopen(avatar_url, timeout=30) as r:
            img = Image.open(io.BytesIO(r.read()))
    if img is None:
        return []
    img = ImageOps.exif_transpose(img).convert("RGBA")
    s = min(img.size)
    img = img.crop(((img.width - s) // 2, (img.height - s) // 2, (img.width + s) // 2, (img.height + s) // 2))
    small = img.resize((grid, grid), Image.LANCZOS)
    rgb = small.convert("RGB")
    # background = median colour of the border pixels; pixels close to it are dropped
    border = [rgb.getpixel((x, y)) for x in range(grid) for y in (0, grid - 1)] + \
             [rgb.getpixel((x, y)) for y in range(grid) for x in (0, grid - 1)]
    bg = tuple(sorted(c[i] for c in border)[len(border) // 2] for i in range(3))
    thr = cfg["portrait"].get("background_threshold", 45)
    gray = ImageOps.autocontrast(rgb.convert("L"), cutoff=2)
    out = []
    for y in range(grid):
        for x in range(grid):
            a = small.getpixel((x, y))[3]
            c = rgb.getpixel((x, y))
            if a < 128 or sum(abs(c[i] - bg[i]) for i in range(3)) < thr:
                continue
            lum = gray.getpixel((x, y)) / 255
            out.append((x, y, min(4, 1 + int(lum * 4))))  # level 1..4
    return out


# ---------------------------------------------------------------- cards
def card_header(cfg, t, px):
    H = 300
    s = [svg_open(H, t)]
    grid = cfg["portrait"].get("grid", 44)
    cell = 248 / grid
    ox, oy = 28, 26
    if px:
        for x, y, lvl in px:
            delay = 0.15 + (y * 0.018) + rnd_jitter(x, y)
            s.append(f'<rect class="pop" {d(delay)} x="{ox+x*cell:.1f}" y="{oy+y*cell:.1f}" '
                     f'width="{cell-1:.1f}" height="{cell-1:.1f}" rx="0.8" fill="{t["ramp"][lvl]}"/>')
    else:  # placeholder grid if no image yet
        for y in range(grid):
            for x in range(grid):
                if (x - grid / 2) ** 2 + (y - grid / 2.3) ** 2 < (grid / 3.2) ** 2:
                    s.append(f'<rect x="{ox+x*cell:.1f}" y="{oy+y*cell:.1f}" width="{cell-1:.1f}" '
                             f'height="{cell-1:.1f}" fill="{t["ramp"][1]}"/>')
    cells, cols = pixel_text_cells(cfg["display_name"])
    avail = W - 310 - 30
    c = min(16, avail / cols)
    nx, ny = 310, 70
    for i, (x, y) in enumerate(sorted(cells)):
        s.append(f'<rect class="pop" {d(0.9 + x*0.03 + y*0.01)} x="{nx+x*c:.1f}" y="{ny+y*c:.1f}" '
                 f'width="{c-2:.1f}" height="{c-2:.1f}" rx="1.2" fill="{t["red"]}"/>')
    ty = ny + 7 * c + 34
    s.append(f'<text class="fade" {d(1.9)} x="{nx}" y="{ty}" font-size="15" font-weight="700" '
             f'fill="{t["text"]}">{escape(cfg["tagline"])}</text>')
    s.append(f'<g class="fade" {d(2.1)}><rect x="{nx}" y="{ty+14}" width="8" height="8" rx="1" fill="{t["red"]}"/>'
             f'<text x="{nx+15}" y="{ty+22}" font-size="12.5" fill="{t["muted"]}">{escape(cfg["location"])}</text></g>')
    s.append(f'<rect x="{nx+15+len(cfg["location"])*7.6+8}" y="{ty+12}" width="7" height="12" fill="{t["red"]}" '
             f'style="animation:blink 1s steps(1) infinite"/>')
    return "\n".join(s) + "</svg>"


def rnd_jitter(x, y):
    return ((x * 7919 + y * 104729) % 100) / 400


def card_about(cfg, t):
    items = cfg["about"]
    H = 70 + len(items) * 34
    s = [svg_open(H, t), heading(t, 28, 38, "about", "git log --graph")]
    gx, y0 = 40, 72
    s.append(f'<line class="fade" {d(0.2)} x1="{gx}" y1="{y0}" x2="{gx}" y2="{y0+(len(items)-1)*34}" '
             f'stroke="{t["red"]}" stroke-width="3"/>')
    for i, it in enumerate(items):
        y = y0 + i * 34
        dl = 0.3 + i * 0.22
        if it.get("head"):
            node = (f'<rect x="{gx-7}" y="{y-7}" width="14" height="14" rx="3" fill="{t["bg"]}" '
                    f'stroke="{t["red"]}" stroke-width="2.5"/>')
        else:
            node = f'<rect x="{gx-6}" y="{y-6}" width="12" height="12" rx="2.5" fill="{t["red"]}"/>'
        head = (f'<text x="{gx+90}" y="{y+4.5}" font-size="13" font-weight="700" fill="{t["red"]}">(HEAD → main)</text>' if it.get("head") else "")
        s.append(f'<g class="fade" {d(dl)}>{node}'
                 f'<text x="{gx+24}" y="{y+4.5}" font-size="13" fill="{t["muted"]}">{escape(it["hash"])}</text>'
                 f'{head}<text x="{gx+90+(106 if it.get("head") else 0)}" y="{y+4.5}" font-size="13" fill="{t["text"]}">{escape(it["msg"])}</text>'
                 f'<text x="{W-28}" y="{y+4.5}" font-size="11" fill="{t["muted"]}" text-anchor="end">'
                 f'{escape(it.get("when",""))}</text></g>')
    return "\n".join(s) + "</svg>"


def card_stack(cfg, t):
    st = cfg["stack"]
    per = 11
    rows = (len(st) + per - 1) // per
    H = 70 + rows * 92
    s = [svg_open(H, t), heading(t, 28, 38, "stack", "ls ~/stack | wc -l", extra=str(len(st)))]
    gap = (W - 56) / per
    for i, it in enumerate(st):
        r, c = divmod(i, per)
        cx = 28 + c * gap + gap / 2
        y = 62 + r * 92
        fs = 16 if len(it["abbr"]) <= 2 else 13
        s.append(f'<g class="pop" {d(0.25 + i*0.07)}>'
                 f'<rect x="{cx-22}" y="{y}" width="44" height="44" rx="6" fill="{it["bg"]}"/>'
                 f'<text x="{cx}" y="{y+22+fs*0.36}" font-size="{fs}" font-weight="800" fill="{it["fg"]}" '
                 f'text-anchor="middle">{escape(it["abbr"])}</text>'
                 f'<text x="{cx}" y="{y+62}" font-size="10.5" fill="{t["muted"]}" text-anchor="middle">'
                 f'{escape(it["name"])}</text></g>')
    return "\n".join(s) + "</svg>"


def card_stats(data, t):
    H = 270
    s = [svg_open(H, t), heading(t, 28, 38, "stats", "gh api user --jq .stats")]
    stats = data["stats"]
    mx = max(stats.values()) or 1
    base, maxh, bw, cs = 220, 140, 52, 9  # bar baseline, max height, bar width, square size
    for i, (k, v) in enumerate(stats.items()):
        x = 40 + i * 80
        n = max(1, round((v / mx) ** 0.5 * (maxh / cs))) if v else 0  # sqrt scale keeps small bars visible
        g = [f'<g class="grow" {d(0.3 + i*0.12)}>']
        for j in range(n):
            lvl = 4 if j >= n - 2 else 3
            for col in range(bw // cs):
                g.append(f'<rect x="{x+col*cs}" y="{base-(j+1)*cs}" width="{cs-1.5}" height="{cs-1.5}" '
                         f'rx="1" fill="{t["ramp"][lvl]}"/>')
        g.append("</g>")
        s.extend(g)
        s.append(f'<text class="fade" {d(0.9+i*0.12)} x="{x+bw/2-1}" y="{base-n*cs-8}" font-size="14" '
                 f'font-weight="800" fill="{t["text"]}" text-anchor="middle">{v:,}</text>')
        s.append(f'<text x="{x+bw/2-1}" y="{base+18}" font-size="11" fill="{t["muted"]}" '
                 f'text-anchor="middle">{k}</text>')
    # language waffle: 10x10 squares
    langs = sorted(data["langs"].items(), key=lambda kv: -kv[1][0])[:5]
    total = sum(v[0] for _, v in langs) or 1
    shares = [(n, v[0] / total) for n, v in langs]
    counts = [round(p * 100) for _, p in shares]
    if counts:
        counts[0] += 100 - sum(counts)
    shades = [t["ramp"][4], t["ramp"][3], t["ramp"][2], "#e8e8e8" if t["bg"] != "#ffffff" else "#8c959f", t["ramp"][1]]
    wx, wy, ws = 470, 66, 14
    k = 0
    for li, cnt in enumerate(counts):
        for _ in range(cnt):
            r, c = divmod(k, 10)
            s.append(f'<rect class="pop" {d(0.5 + k*0.012)} x="{wx+c*ws}" y="{wy+r*ws}" width="{ws-2}" '
                     f'height="{ws-2}" rx="1.5" fill="{shades[li]}"/>')
            k += 1
    s.append(f'<text x="{wx}" y="{wy+10*ws+18}" font-size="11" fill="{t["muted"]}">languages</text>')
    for li, (n, p) in enumerate(shares):
        y = wy + 8 + li * 24
        s.append(f'<g class="fade" {d(1.2+li*0.1)}><rect x="{wx+160}" y="{y-9}" width="10" height="10" rx="1.5" '
                 f'fill="{shades[li]}"/><text x="{wx+178}" y="{y}" font-size="12" fill="{t["text"]}">{escape(n)}</text>'
                 f'<text x="{W-28}" y="{y}" font-size="12" fill="{t["muted"]}" text-anchor="end">{p*100:.1f}%</text></g>')
    return "\n".join(s) + "</svg>"


def streaks(days):
    counts = [x["contributionCount"] for x in days]
    longest = run = 0
    for c in counts:
        run = run + 1 if c else 0
        longest = max(longest, run)
    cur, i = 0, len(counts) - 1
    if i >= 0 and counts[i] == 0:  # today not done yet doesn't break the streak
        i -= 1
    while i >= 0 and counts[i]:
        cur += 1
        i -= 1
    return cur, longest


def card_streak(data, t):
    H = 210
    days = data["days"]
    cur, longest = streaks(days)
    s = [svg_open(H, t), heading(t, 28, 38, "streak", "git log --since='1 year ago' --oneline | wc -l",
                                  extra=f"{data['total']:,}")]
    ox, oy, c = 60, 78, 11
    mx = max((x["contributionCount"] for x in days), default=1) or 1
    weeks, col, last_month = [], 0, None
    for i, day in enumerate(days):
        if i and day["weekday"] == 0:
            col += 1
        n = day["contributionCount"]
        lvl = 0 if n == 0 else min(4, 1 + int(3 * n / mx + 0.5))
        x, y = ox + col * c, oy + day["weekday"] * c
        s.append(f'<rect class="pop" {d(0.2 + col*0.025)} x="{x}" y="{y}" width="{c-2}" height="{c-2}" rx="2" '
                 f'fill="{t["ramp"][lvl]}"/>')
        m = day["date"][5:7]
        if m != last_month and day["weekday"] == 0:
            last_month = m
            s.append(f'<text x="{x}" y="{oy-8}" font-size="10" fill="{t["muted"]}">'
                     f'{dt.date(2000, int(m), 1).strftime("%b")}</text>')
    for r, lab in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        s.append(f'<text x="28" y="{oy+r*c+8}" font-size="9.5" fill="{t["muted"]}">{lab}</text>')
    sx = ox + (col + 1) * c + 26
    for i, (val, lab) in enumerate(((cur, "current streak"), (longest, "longest streak"))):
        y = oy + 18 + i * 52
        s.append(f'<g class="fade" {d(1.4+i*0.2)}><text x="{sx}" y="{y}" font-size="22" font-weight="800" '
                 f'fill="{t["red"]}">{val}<tspan font-size="12" fill="{t["muted"]}"> days</tspan></text>'
                 f'<text x="{sx}" y="{y+18}" font-size="10.5" fill="{t["muted"]}">{lab}</text></g>')
    return "\n".join(s) + "</svg>"


def card_projects(cfg, data, t):
    repos = (data["pinned"] or cfg.get("projects_fallback", []))[:4]
    rows = (len(repos) + 1) // 2
    H = 66 + rows * 120
    s = [svg_open(H, t), heading(t, 28, 38, "projects", "gh repo list --pinned")]
    cw = (W - 56 - 20) / 2
    for i, r in enumerate(repos):
        row, col = divmod(i, 2)
        x, y = 28 + col * (cw + 20), 58 + row * 120
        g = [f'<g class="fade" {d(0.3+i*0.15)}>',
             f'<rect x="{x}" y="{y}" width="{cw}" height="104" rx="8" fill="none" stroke="{t["border"]}"/>',
             f'<rect x="{x+14}" y="{y+14}" width="10" height="12" rx="1.5" fill="none" stroke="{t["muted"]}"/>',
             f'<text x="{x+32}" y="{y+25}" font-size="13.5" font-weight="700" fill="{t["red"]}">{escape(r["name"])}</text>',
             f'<text x="{x+cw-14}" y="{y+24}" font-size="10" fill="{t["muted"]}" text-anchor="end">Public</text>']
        for li, line in enumerate(wrap(r.get("description", ""), int(cw / 7.1))[:2]):
            g.append(f'<text x="{x+14}" y="{y+48+li*16}" font-size="11.5" fill="{t["text"]}">{escape(line)}</text>')
        tx = x + 14
        if r.get("language"):
            g.append(f'<rect x="{tx}" y="{y+82}" width="9" height="9" rx="1.5" fill="{r.get("language_color") or t["red"]}"/>')
            g.append(f'<text x="{tx+14}" y="{y+90}" font-size="10.5" fill="{t["muted"]}">{escape(r["language"])}</text>')
            tx += 24 + len(r["language"]) * 6.6
        for tp in r.get("topics", [])[:3]:
            g.append(f'<text x="{tx}" y="{y+90}" font-size="10.5" fill="{t["muted"]}">#{escape(tp)}</text>')
            tx += 18 + len(tp) * 6.6
        g.append("</g>")
        s.extend(g)
    return "\n".join(s) + "</svg>"


def card_footer(data, t):
    H = 112
    n = sum(data["stats"].values())
    s = [svg_open(H, t)]
    s.append(f'<text class="fade" {d(0.1)} x="28" y="36" font-size="13" fill="{t["text"]}">'
             f'<tspan fill="{t["red"]}">$</tspan> git push origin main</text>')
    s.append(f'<text class="fade" {d(0.4)} x="28" y="58" font-size="11.5" fill="{t["muted"]}">'
             f'Writing objects: 100% ({n:,}/{n:,}), done.</text>')
    blocks = 46
    for i in range(blocks):
        s.append(f'<rect class="pop" {d(0.6 + i*0.035)} x="{28+i*11.4}" y="72" width="9.4" height="12" rx="1.5" '
                 f'fill="{t["ramp"][4 if i % 9 else 3]}"/>')
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%d %b %Y")
    s.append(f'<text class="fade" {d(2.8)} x="{W-28}" y="84" font-size="11" fill="{t["red"]}" text-anchor="end">'
             f'Everything up-to-date · {stamp}</text>')
    return "\n".join(s) + "</svg>"


# ---------------------------------------------------------------- main
def main():
    cfg = json.loads((ROOT / "config.json").read_text())
    data = demo_data() if "--demo" in sys.argv else fetch(cfg["username"])
    try:
        px = portrait_pixels(cfg, data["avatar"], cfg["portrait"].get("grid", 44))
    except Exception as e:  # never fail the whole build over the picture
        print("portrait skipped:", e)
        px = []
    for name, t in THEMES.items():
        out = OUT / name
        out.mkdir(parents=True, exist_ok=True)
        cards = {
            "header": card_header(cfg, t, px), "about": card_about(cfg, t), "stack": card_stack(cfg, t),
            "stats": card_stats(data, t), "streak": card_streak(data, t),
            "projects": card_projects(cfg, data, t), "footer": card_footer(data, t),
        }
        for k, v in cards.items():
            (out / f"{k}.svg").write_text(v, encoding="utf-8")
    print("built", ", ".join(cards), "→", OUT)


if __name__ == "__main__":
    main()
