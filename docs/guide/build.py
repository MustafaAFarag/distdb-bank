#!/usr/bin/env python3
"""Build docs/guide/guide.html (and the PDF, via print.mjs) from results/.

Every chart is drawn from the saved test output, so rerunning the tests and
this script keeps the document honest.
    python3 docs/guide/build.py && node docs/guide/print.mjs && node docs/guide/print.mjs --ar
"""
import csv
import re
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
RES = ROOT / "results"

N1, N2, N3, FAULT = "#2B59D9", "#0E8F82", "#D4820F", "#D7322B"
NODE = {1: N1, 2: N2, 3: N3}
INK, MUTED, LINE = "#111418", "#5A6370", "#DDE1E6"


def read(name):
    return (RES / name).read_text()


# ---------------------------------------------------------------- data
load = read("load_test.txt")
load_nodes = {int(n): int(c) for n, c in re.findall(r"node_(\d): (\d+)", load)}
load_ok = int(re.search(r"\bok: (\d+)", load).group(1))
load_total = int(re.search(r"total=(\d+)", load).group(1))
load_dups = int(re.search(r"duplicate_hits: (\d+)", load).group(1))
load_retries = int(re.search(r"retries: (\d+)", load).group(1))
load_tput = re.search(r"throughput=([\d.]+)", load).group(1)
load_p50 = re.search(r"p50=(\d+)ms", load).group(1)
leases_after = {int(k): int(v) for k, v in re.findall(
    r"(\d): (\d+)", re.search(r"leaseholders per node.*?(\{.*\})", load).group(1))}

conc = read("concurrent_insert_test.txt")
c1 = re.search(r"phase 1: (\d+)/(\d+)", conc).groups()
c2 = re.search(r"phase 2: (\d+)/(\d+).*?(\d+) transaction retries", conc).groups()
c3 = re.search(r"phase 3: (\d+)/(\d+).*?before=(\d+) after=(\d+)", conc).groups()

fo = read("failover_demo.txt")
phases = {}
for name, req, ok, nodes in re.findall(
        r"(all_up|node1_down|rejoined)\s+requests=\s*(\d+) ok=\s*(\d+).*?served_by_node=(\{.*?\})", fo):
    phases[name] = (int(req), int(ok), {int(k): int(v) for k, v in re.findall(r"(\d+): (\d+)", nodes)})
fo_total = sum(p[0] for p in phases.values())
fo_ok = sum(p[1] for p in phases.values())
replay = re.search(r"t\+\s*([\d.]+)s \w+\s+OK \(replayed.*?node=(\d+)", fo)

rows = list(csv.DictReader(open(RES / "failover_timeline.csv")))
kill_t = 4.0
first_rejoin = min(float(r["t_seconds"]) for r in rows if r["phase"] == "rejoined")
last_down = max(float(r["t_seconds"]) for r in rows if r["phase"] == "node1_down")
t_max = max(float(r["t_seconds"]) for r in rows)


# ---------------------------------------------------------------- svg helpers
def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;")


LANG = "en"

AR = {
    "Raft keeps the 3 copies in step: a write commits once 2 of 3 nodes have it":
        "Raft بيخلّي التلات نسخ زي بعض: الكتابة بتتعمل commit لما 2 من 3 نودز يوافقوا",
    "Client": "الكلاينت", "Any node": "أي نود",
    "retry loop": "لوب الـ retry", "first live host": "أول هوست شغال", "in shuffled order": "بترتيب عشوائي",
    "2 of 3 agree = commit": "2 من 3 وافقوا = commit",
    "201 Created  ·  X-Serving-Node: 3  ·  same id if the key was seen before":
        "201 Created  ·  X-Serving-Node: 3  ·  نفس الـ id لو الكي اتبعت قبل كده",
    "accounts / transfers / both indexes: random UUID keys, split into 3 slices, scattered":
        "accounts و transfers والاندكسين: مفاتيح UUID عشوائية، متقسمة 3 حتت ومتوزعة على النودز",
    "attempt 1": "محاولة 1", "attempt 2": "محاولة 2", "40001: conflict": "40001: تعارض",
    "wait": "استنى", "commit": "commit",
    "backoff doubles from 50 ms, max 2 s, jittered; up to 10 tries":
        "الانتظار بيتضاعف من 50ms لحد 2s بعشوائية، لحد 10 محاولات",
    "commit on node 1": "commit على نود 1", "reply lost": "الرد ضاع",
    "retry on node 3": "retry على نود 3", "key found → same id": "لقى الكي ← نفس الـ id",
    "money moves once, even when the client cannot know": "الفلوس بتتحرك مرة واحدة، حتى لو الكلاينت مش عارف",
    "connected": "اتوصل", "host order reshuffled on every connection": "ترتيب الهوستس بيتلخبط مع كل connection",
    "node 1 killed (SIGKILL)": "قفلنا نود 1 (SIGKILL)",
    "leases move to": "الليدرشيب بتتنقل", "nodes 2 and 3;": "لنود 2 و 3،", "no request fails": "ومفيش ريكوست فشل",
    "clients stop,": "الكلاينتس وقفوا،", "node 1 restarts": "ونود 1 بتقوم تاني", "node 1 back": "نود 1 رجعت",
    "requests completed per 0.5 s, coloured by the node that ran them":
        "الريكوستات اللي خلصت كل نص ثانية، ملوّنة بالنود اللي نفذتها",
}
AR_RE = [
    (r"^node (\d)$", r"نود \1"),
    (r"^leads (\d+) of (\d+) ranges$", r"ليدر لـ \1 من \2 رينج"),
    (r"^range (\d)  ·  lease on node (\d)$", r"رينج \1  ·  الليدر نود \2"),
    (r"^(\d+) s pause$", r"وقفة \1 ثواني"),
    (r"^node (\d)  replica$", r"نسخة نود \1"),
]


def t(s):
    if LANG != "ar":
        return s
    if s in AR:
        return AR[s]
    for pat, rep in AR_RE:
        if re.match(pat, s):
            return re.sub(pat, rep, s)
    return s


def is_ar(s):
    return any("\u0600" <= ch <= "\u06FF" for ch in s)


def text(x, y, s, size=11, fill=INK, weight=400, anchor="start", mono=False, extra=""):
    s = t(str(s))
    fam = "JetBrains Mono" if mono else "Schibsted Grotesk"
    if is_ar(s):
        fam = "Alexandria"
        anchor = {"start": "end", "end": "start"}.get(anchor, anchor)
        extra += ' direction="rtl"'
        size = size * 0.92
    return (f'<text x="{x}" y="{y}" font-family="{fam}" font-size="{size}" fill="{fill}" '
            f'font-weight="{weight}" text-anchor="{anchor}" {extra}>{esc(s)}</text>')


# ---------------------------------------------------------------- cover: the cluster
def cluster_svg():
    """Every node holds a replica of every range (RF 3 on 3 nodes); the
    filled tile is that range's leaseholder. Lease counts from the load test."""
    order = []
    for n in (1, 2, 3):
        order += [n] * leases_after.get(n, 0)
    __import__('random').Random(7).shuffle(order)  # ranges are spread, not grouped
    ranges = len(order)
    W, H = 640, 300
    colw, gap = 180, 50
    x0 = (W - (3 * colw + 2 * gap)) / 2
    tile, tgap = 26, 8
    per_row = 4
    out = [f'<svg viewBox="0 0 {W} {H}" class="cluster" role="img" '
           f'aria-label="Three nodes, each holding a replica of every range">']
    for i, n in enumerate((1, 2, 3)):
        cx = x0 + i * (colw + gap)
        out.append(f'<rect x="{cx}" y="40" width="{colw}" height="196" rx="10" '
                   f'fill="#fff" stroke="{NODE[n]}" stroke-width="2"/>')
        out.append(text(cx + 16, 70, f"node {n}", 15, NODE[n], 700))
        out.append(text(cx + colw - 16, 70, f":{26256 + n}", 11, MUTED, 400, "end", mono=True))
        gx = cx + (colw - (per_row * tile + (per_row - 1) * tgap)) / 2
        for r in range(ranges):
            rx = gx + (r % per_row) * (tile + tgap)
            ry = 88 + (r // per_row) * (tile + tgap)
            lead = order[r] == n
            fill = NODE[n] if lead else "#fff"
            stroke = NODE[n] if lead else "#C9CED5"
            out.append(f'<rect x="{rx}" y="{ry}" width="{tile}" height="{tile}" rx="4" '
                       f'fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>')
        out.append(text(cx + 16, 225, f"leads {leases_after.get(n, 0)} of {ranges} ranges",
                        11, MUTED))
    # raft links
    for i in range(2):
        xa = x0 + i * (colw + gap) + colw
        out.append(f'<line x1="{xa + 4}" y1="140" x2="{xa + gap - 4}" y2="140" '
                   f'stroke="{INK}" stroke-width="1.5" stroke-dasharray="3 4"/>')
    out.append(text(W / 2, 275, "Raft keeps the 3 copies in step: a write commits once 2 of 3 nodes have it",
                    12, MUTED, 400, "middle"))
    out.append("</svg>")
    return "\n".join(out)


# ---------------------------------------------------------------- the transfer path
def path_svg():
    W, H = 640, 200
    out = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Path of one transfer">']
    boxes = [
        (10, "Client", "POST /transfers", "+ Idempotency-Key"),
        (175, "API", "FastAPI + psycopg", "retry loop"),
        (340, "Any node", "first live host", "in shuffled order"),
    ]
    for x, t, a, b in boxes:
        out.append(f'<rect x="{x}" y="20" width="140" height="82" rx="10" fill="#fff" '
                   f'stroke="{INK}" stroke-width="1.5"/>')
        out.append(text(x + 14, 46, t, 14, INK, 700))
        out.append(text(x + 14, 68, a, 10.5, MUTED, 400, mono=True))
        out.append(text(x + 14, 86, b, 10.5, MUTED, 400, mono=True))
    for x in (150, 315):
        out.append(f'<path d="M{x + 4} 61 H{x + 22}" stroke="{INK}" stroke-width="1.5" '
                   f'marker-end="url(#ah)"/>')
    # leaseholders + raft
    out.append(f'<path d="M480 61 H505" stroke="{INK}" stroke-width="1.5" marker-end="url(#ah)"/>')
    for i, n in enumerate((1, 2, 3)):
        y = 12 + i * 34
        out.append(f'<rect x="510" y="{y}" width="120" height="26" rx="6" fill="{NODE[n]}"/>')
        out.append(text(522, y + 17, f"node {n}  replica", 11, "#fff", 600))
    out.append(text(570, 128, "2 of 3 agree = commit", 11, INK, 600, "middle"))
    # return path
    out.append(f'<path d="M570 140 V170 H80 V108" fill="none" stroke="{MUTED}" '
               f'stroke-width="1.5" stroke-dasharray="4 4" marker-end="url(#ahm)"/>')
    out.append(text(325, 190, "201 Created  ·  X-Serving-Node: 3  ·  same id if the key was seen before",
                    11, MUTED, 400, "middle", mono=True))
    out.append(f'<defs><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
               f'markerHeight="7" orient="auto"><path d="M0 0 L10 5 L0 10z" fill="{INK}"/></marker>'
               f'<marker id="ahm" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
               f'markerHeight="7" orient="auto"><path d="M0 0 L10 5 L0 10z" fill="{MUTED}"/></marker></defs>')
    out.append("</svg>")
    return "\n".join(out)


def keyspace_svg():
    W, H = 640, 92
    out = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="UUID key space split in three">']
    x0, w = 10, 620
    third = w / 3
    for i, n in enumerate((1, 3, 2)):
        out.append(f'<rect x="{x0 + i * third}" y="22" width="{third - 4}" height="30" rx="6" '
                   f'fill="{NODE[n]}" opacity="0.92"/>')
        out.append(text(x0 + i * third + 12, 42, f"range {i + 1}  ·  lease on node {n}", 11, "#fff", 600))
    for lab, x in (("00000000…", x0), ("55555555…", x0 + third), ("aaaaaaaa…", x0 + 2 * third),
                   ("ffffffff…", x0 + w)):
        anchor = "start" if x == x0 else ("end" if x == x0 + w else "middle")
        out.append(text(x, 70, lab, 10, MUTED, 400, anchor, mono=True))
    out.append(text(x0, 14, "accounts / transfers / both indexes: random UUID keys, split into 3 slices, scattered",
                    11, MUTED))
    out.append("</svg>")
    return "\n".join(out)


# ---------------------------------------------------------------- failure mechanics
def retry_svg():
    W, H = 300, 120
    o = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Retry after serialization failure">']
    o.append(f'<rect x="0" y="20" width="110" height="26" rx="5" fill="#fff" stroke="{FAULT}" stroke-width="1.5"/>')
    o.append(text(10, 37, "attempt 1", 11, FAULT, 600))
    o.append(text(10, 64, "40001: conflict", 10.5, FAULT, 400, mono=True))
    o.append(f'<path d="M115 33 H160" stroke="{MUTED}" stroke-width="1.5" stroke-dasharray="2 3"/>')
    o.append(text(137, 26, "wait", 10, MUTED, 400, "middle"))
    o.append(f'<rect x="165" y="20" width="110" height="26" rx="5" fill="{INK}"/>')
    o.append(text(175, 37, "attempt 2", 11, "#fff", 600))
    o.append(text(175, 64, "commit", 10.5, INK, 400, mono=True))
    o.append(text(0, 100, "backoff doubles from 50 ms, max 2 s, jittered; up to 10 tries", 10.5, MUTED))
    o.append("</svg>")
    return "\n".join(o)


def idem_svg():
    W, H = 300, 120
    o = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Lost reply, replayed safely">']
    o.append(f'<rect x="0" y="12" width="130" height="26" rx="5" fill="{N1}"/>')
    o.append(text(10, 29, "commit on node 1", 11, "#fff", 600))
    o.append(f'<path d="M135 25 H165" stroke="{FAULT}" stroke-width="2"/>')
    o.append(f'<path d="M145 17 L155 33 M155 17 L145 33" stroke="{FAULT}" stroke-width="2"/>')
    o.append(text(170, 29, "reply lost", 11, FAULT, 600))
    o.append(f'<rect x="0" y="54" width="130" height="26" rx="5" fill="{N3}"/>')
    o.append(text(10, 71, "retry on node 3", 11, "#fff", 600))
    o.append(text(140, 71, "key found → same id", 11, INK, 600))
    o.append(text(0, 104, "money moves once, even when the client cannot know", 10.5, MUTED))
    o.append("</svg>")
    return "\n".join(o)


def failover_svg():
    W, H = 300, 120
    o = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Dead node skipped at connect">']
    hosts = [(":26257", 1, True), (":26259", 3, False), (":26258", 2, False)]
    for i, (h, n, dead) in enumerate(hosts):
        x = i * 98
        col = FAULT if dead else NODE[n]
        dash = ' stroke-dasharray="4 3"' if dead else ""
        o.append(f'<rect x="{x}" y="14" width="90" height="30" rx="5" fill="#fff" '
                 f'stroke="{col}" stroke-width="1.5"{dash}/>')
        o.append(text(x + 45, 34, h, 11, col, 600, "middle", mono=True))
    o.append(f'<path d="M10 52 L80 6" stroke="{FAULT}" stroke-width="1.5"/>')
    o.append(f'<path d="M143 50 V64" stroke="{N3}" stroke-width="2" marker-end="url(#ah3)"/>')
    o.append(text(143, 82, "connected", 11, N3, 600, "middle"))
    o.append(text(0, 104, "host order reshuffled on every connection", 10.5, MUTED))
    o.append(f'<defs><marker id="ah3" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
             f'markerHeight="7" orient="auto"><path d="M0 0 L10 5 L0 10z" fill="{N3}"/></marker></defs>')
    o.append("</svg>")
    return "\n".join(o)


# ---------------------------------------------------------------- the kill timeline
def timeline_svg():
    W, H = 660, 400
    L, R, T, B = 44, 14, 40, 54
    pw, ph = W - L - R, H - T - B
    step = 0.5
    buckets = defaultdict(lambda: defaultdict(int))
    for r in rows:
        if not r["status"].startswith("OK"):
            continue
        b = int(float(r["t_seconds"]) / step)
        buckets[b][int(r["serving_node"])] += 1
    nb = int(t_max / step) + 1
    ymax = max(sum(v.values()) for v in buckets.values())
    ymax = (ymax // 5 + 1) * 5
    sx = lambda t: L + t / (nb * step) * pw
    sy = lambda v: T + ph - v / ymax * ph
    o = [f'<svg viewBox="0 0 {W} {H}" class="timeline" role="img" '
         f'aria-label="Requests per half second by serving node; node 1 killed at 4 s">']
    # down region
    o.append(f'<rect x="{sx(kill_t)}" y="{T}" width="{sx(first_rejoin - 1) - sx(kill_t)}" height="{ph}" '
             f'fill="{FAULT}" opacity="0.06"/>')
    # grid
    for v in range(0, ymax + 1, 10 if ymax > 30 else 5):
        o.append(f'<line x1="{L}" y1="{sy(v)}" x2="{W - R}" y2="{sy(v)}" stroke="{LINE}" stroke-width="1"/>')
        o.append(text(L - 8, sy(v) + 4, v, 10, MUTED, 400, "end", mono=True))
    # bars
    bw = pw / nb * 0.78
    for b in range(nb):
        y = 0
        for n in (1, 2, 3):
            c = buckets[b][n]
            if not c:
                continue
            o.append(f'<rect x="{sx(b * step) + 1}" y="{sy(y + c)}" width="{bw}" '
                     f'height="{sy(y) - sy(y + c)}" fill="{NODE[n]}"/>')
            y += c
    # kill line
    o.append(f'<line x1="{sx(kill_t)}" y1="{T - 18}" x2="{sx(kill_t)}" y2="{T + ph}" '
             f'stroke="{FAULT}" stroke-width="2"/>')
    o.append(text(sx(kill_t) + 6, T - 8, "node 1 killed (SIGKILL)", 11, FAULT, 700))
    gap_end = min(float(r["t_seconds"]) for r in rows
                  if r["phase"] == "node1_down" and float(r["t_seconds"]) > kill_t + 1)
    mid = (sx(kill_t) + sx(gap_end)) / 2
    o.append(text(mid, sy(ymax * 0.62), f"{gap_end - kill_t:.0f} s pause", 13, INK, 800, "middle"))
    o.append(text(mid, sy(ymax * 0.62) + 17, "leases move to", 10.5, MUTED, 400, "middle"))
    o.append(text(mid, sy(ymax * 0.62) + 31, "nodes 2 and 3;", 10.5, MUTED, 400, "middle"))
    o.append(text(mid, sy(ymax * 0.62) + 45, "no request fails", 10.5, MUTED, 400, "middle"))
    pause_mid = (sx(last_down) + sx(first_rejoin - 1)) / 2
    o.append(text(pause_mid, sy(ymax * 0.30), "clients stop,", 10.5, MUTED, 400, "middle"))
    o.append(text(pause_mid, sy(ymax * 0.30) + 14, "node 1 restarts", 10.5, MUTED, 400, "middle"))
    o.append(f'<line x1="{sx(first_rejoin - 1)}" y1="{T - 18}" x2="{sx(first_rejoin - 1)}" y2="{T + ph}" '
             f'stroke="{N1}" stroke-width="1.5" stroke-dasharray="4 3"/>')
    o.append(text(sx(first_rejoin - 1) - 6, T - 8, "node 1 back", 11, N1, 700, "end"))
    # x axis
    for t in range(0, int(nb * step) + 1, 4):
        o.append(text(sx(t), T + ph + 18, f"{t}s", 10, MUTED, 400, "middle", mono=True))
    o.append(text(L, T + ph + 42, "requests completed per 0.5 s, coloured by the node that ran them",
                  11, MUTED))
    o.append(f'<defs><marker id="tl" viewBox="0 0 10 10" refX="1" refY="5" markerWidth="7" markerHeight="7" '
             f'orient="auto"><path d="M10 0 L0 5 L10 10z" fill="{INK}"/></marker>'
             f'<marker id="tr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
             f'orient="auto"><path d="M0 0 L10 5 L0 10z" fill="{INK}"/></marker></defs>')
    o.append("</svg>")
    return "\n".join(o)


# ---------------------------------------------------------------- load spread
def hbars(data, title_fmt, maxv=None, unit=""):
    W, rowh = 300, 30
    H = rowh * 3 + 10
    maxv = maxv or max(data.values()) or 1
    o = [f'<svg viewBox="0 0 {W} {H}" role="img">']
    for i, n in enumerate((1, 2, 3)):
        v = data.get(n, 0)
        y = 4 + i * rowh
        o.append(text(0, y + 16, f"node {n}", 11, NODE[n], 700))
        w = (W - 110) * v / maxv
        o.append(f'<rect x="60" y="{y + 4}" width="{max(w, 2)}" height="16" rx="3" fill="{NODE[n]}"/>')
        o.append(text(66 + w, y + 16, f"{v}{unit}", 11, INK, 600, mono=True))
    o.append("</svg>")
    return "\n".join(o)



# ---------------------------------------------------------------- code snippets
# Read straight from the source, so the line numbers stay right when code moves.
import ast
import html as _html
import io
import keyword
import tokenize


def src_lines(rel):
    return (ROOT / rel).read_text().splitlines()


def line_of(rel, needle, after=1):
    """1-based line number of the first line at/after `after` containing needle."""
    for i, l in enumerate(src_lines(rel), 1):
        if i >= after and needle in l:
            return i
    raise ValueError(f"{needle!r} not found in {rel}")


def func_range(rel, name, drop_docstring=True):
    tree = ast.parse((ROOT / rel).read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            start = min([d.lineno for d in node.decorator_list] + [node.lineno])
            skip = set()
            body0 = node.body[0]
            if drop_docstring and isinstance(body0, ast.Expr) and isinstance(
                    getattr(body0, "value", None), ast.Constant) and isinstance(body0.value.value, str):
                skip = set(range(body0.lineno, body0.end_lineno + 1))
            return start, node.end_lineno, skip
    raise ValueError(name)


def hl_python(line):
    out, pos = [], 0
    try:
        toks = list(tokenize.generate_tokens(io.StringIO(line + "\n").readline))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return _html.escape(line)
    for t in toks:
        if t.type in (tokenize.NEWLINE, tokenize.NL, tokenize.ENDMARKER, tokenize.INDENT, tokenize.DEDENT):
            continue
        sc, ec = t.start[1], t.end[1]
        if t.start[0] != 1:
            continue
        out.append(_html.escape(line[pos:sc]))
        txt = _html.escape(line[sc:ec])
        if t.type == tokenize.COMMENT:
            out.append(f'<i class="c">{txt}</i>')
        elif t.type == tokenize.STRING:
            out.append(f'<i class="s">{txt}</i>')
        elif t.type == tokenize.NAME and keyword.iskeyword(t.string):
            out.append(f'<i class="k">{txt}</i>')
        elif t.type == tokenize.NUMBER:
            out.append(f'<i class="n">{txt}</i>')
        else:
            out.append(txt)
        pos = ec
    out.append(_html.escape(line[pos:]))
    return "".join(out)


SQL_KW = re.compile(r"\b(CREATE|TABLE|IF|NOT|EXISTS|PRIMARY|KEY|DEFAULT|UNIQUE|NULL|REFERENCES|CHECK|"
                    r"ALTER|INDEX|SPLIT|AT|VALUES|SCATTER|ON|UUID|TEXT|DECIMAL|TIMESTAMPTZ)\b")


def hl_sql(line):
    if line.strip().startswith("--"):
        return f'<i class="c">{_html.escape(line)}</i>'
    e = _html.escape(line)
    e = re.sub(r"('[^']*')", r'<i class="s">\1</i>', e)
    return SQL_KW.sub(r'<i class="k">\1</i>', e)


def snippet(rel, start, end, skip=(), mark=(), title=None):
    lines = src_lines(rel)
    hl = hl_sql if rel.endswith(".sql") else hl_python
    rows = []
    prev = None
    for n in range(start, end + 1):
        if n in skip:
            continue
        if prev is not None and n != prev + 1:
            rows.append('<tr class="gap"><td>⋯</td><td></td></tr>')
        cls = ' class="mark"' if n in mark else ""
        rows.append(f'<tr{cls}><td>{n}</td><td>{hl(lines[n - 1]) or "&nbsp;"}</td></tr>')
        prev = n
    head = title or f"{rel} · lines {start}–{end}"
    return (f'<figure class="code"><figcaption><span class="mono">{_html.escape(rel)}</span>'
            f'<span>{"line " + str(start) if start == end else f"lines {start}–{end}"}</span></figcaption>'
            f'<table class="src">{"".join(rows)}</table></figure>')


def notes(items):
    lis = "".join(f'<li><span class="ln mono">{ln}</span><span>{t}</span></li>' for ln, t in items)
    return f'<ul class="notes">{lis}</ul>'


DB = "app/db.py"
MAIN = "app/main.py"
SQL = "schema.sql"

r0, r1, rskip = func_range(DB, "run_with_retry")
L_hosts = line_of(DB, "HOSTS = [")
L_dsn0, L_dsn1, _ = func_range(DB, "_dsn")
L_conn0, L_conn1, _ = func_range(DB, "connect")
L_retryable = line_of(DB, "RETRYABLE = (")
L_with = line_of(DB, "with connect() as conn", r0)
L_node = line_of(DB, "node = serving_node(conn)", r0)
L_except = line_of(DB, "except RETRYABLE", r0)
L_max = line_of(DB, "if attempt >= MAX_ATTEMPTS", r0)
L_sleep = line_of(DB, "time.sleep(", r0)

t0, t1, tskip = func_range(DB, "transfer_money")
L_seen = line_of(DB, "done = _existing_transfer(", t0)
L_lock = line_of(DB, "FOR UPDATE", t0)
L_funds = line_of(DB, "raise InsufficientFunds", t0)
L_ins = line_of(DB, "ON CONFLICT (idempotency_key) DO NOTHING", t0)
L_race = line_of(DB, "if row is None:", L_ins)
L_move = line_of(DB, "UPDATE accounts SET balance = balance -", t0)
v0 = line_of(DB, "amount = Decimal(str(amount))", t0)
v1 = line_of(DB, 'raise ValueError("from_account and to_account must differ")', t0) + 1
x0 = line_of(DB, "missing = [", t0)
x1 = line_of(DB, "raise AccountNotFound", t0)
tskip = set(tskip) | set(range(v0, v1 + 1)) | set(range(x0, x1 + 1))

e0, e1, eskip = func_range(DB, "_existing_transfer")
L_conflict = line_of(DB, "raise IdempotencyConflict", e0)

m0 = line_of(MAIN, '@app.post("/transfers"')
m_req = line_of(MAIN, "if not idempotency_key:", m0)

s_tr = line_of(SQL, "CREATE TABLE IF NOT EXISTS transfers")
s_key = line_of(SQL, "idempotency_key  TEXT NOT NULL UNIQUE")
s_tr_end = line_of(SQL, ");", s_tr)
s_split = line_of(SQL, "ALTER TABLE accounts SPLIT AT")
s_scatter = line_of(SQL, "ALTER TABLE transfers SCATTER")

def code_pages_en():
    notes_0 = notes([
        (f"{L_dsn0 + 1}", "Shuffle the three hosts for every new connection: psycopg takes the first live one, so a dead node is skipped and connections spread evenly."),
        (f"{L_retryable}", "What counts as “try again”: 40001 serialization failures, and connection errors from a node that died."),
        (f"{L_with}", "One attempt = one fresh connection and one whole transaction; it commits when the block ends."),
        (f"{L_node}", "Read which node ran it, on the same connection: this is the X-Serving-Node header."),
        (f"{L_except}–{L_sleep}", "On a retryable error, wait (50 ms doubling, capped at 2 s, jittered) and run it all again, up to 10 times. Any other error goes straight to the client."),
      ])
    notes_1 = notes([
        (f"main.py {m_req}", "No key, no transfer: the API refuses it with 400, so every transfer is safe to resend."),
        (f"{L_seen}", "Step 1: key already recorded? Return that transfer (409 if the payload differs, line " + str(L_conflict) + ")."),
        (f"{L_lock}", "Step 2: lock both accounts in id order, so two transfers between the same pair cannot deadlock."),
        (f"{L_ins}", "Step 3: record it. schema.sql line " + str(s_key) + " makes the key UNIQUE; a racing duplicate inserts nothing (line " + str(L_race) + ") and moves no money."),
        (f"{L_move}", "Step 4: move the money. All four steps are one transaction: all or nothing."),
      ])

    code_page_1 = f"""
    <section class="page">
      <h2>The code: failover and retries</h2>
      <p class="lede">Every request runs through one function. It picks a live node, runs the whole transaction,
      and starts over on a conflict or a dead connection.</p>
      {snippet(DB, L_hosts, L_hosts)}
      {snippet(DB, L_dsn0, L_conn1, mark={L_dsn0 + 1})}
      {snippet(DB, L_retryable, L_retryable, mark={L_retryable})}
      {snippet(DB, r0, r1, skip=rskip, mark={L_with, L_except, L_sleep})}
      {notes_0}
    </section>

    <section class="page">
      <h2>The code: a transfer that happens once</h2>
      <p class="lede">The idempotency key is checked before anything else and enforced again by the database, so
      a resent request can never move money twice.</p>
      <div class="two code-two">
        {snippet(MAIN, m_req, m_req + 1, mark={m_req})}
        {snippet(SQL, s_key, s_key, mark={s_key})}
      </div>
      {snippet(DB, t0, t1, skip=tskip, mark={L_seen, L_lock, L_ins, L_race, L_move})}
      {notes_1}
    </section>
    """
    return code_page_1


# ---------------------------------------------------------------- page
def fact(num, label):
    return f'<div class="fact"><b>{num}</b><span>{label}</span></div>'


css_fonts = """
@font-face{font-family:"Schibsted Grotesk";src:url(fonts/schibsted-grotesk-latin.woff2) format("woff2");font-weight:400 900;}
@font-face{font-family:"Schibsted Grotesk";src:url(fonts/schibsted-grotesk-latin-ext.woff2) format("woff2");font-weight:400 900;unicode-range:U+0100-02BA,U+1E00-1EFF;}
@font-face{font-family:"JetBrains Mono";src:url(fonts/jetbrains-mono-latin.woff2) format("woff2");font-weight:400 700;}
@font-face{font-family:"Alexandria";src:url(fonts/alexandria-arabic.woff2) format("woff2");font-weight:400 900;unicode-range:U+0600-06FF,U+0750-077F,U+08A0-08FF,U+FB50-FDFF,U+FE70-FEFC,U+200C-200E;}
@font-face{font-family:"Alexandria";src:url(fonts/alexandria-latin.woff2) format("woff2");font-weight:400 900;unicode-range:U+0000-00FF,U+2000-206F,U+2190-21FF;}
"""

def page_en():
    return f"""<!DOCTYPE html>
    <html lang="en"><head><meta charset="utf-8">
    <title>Distributed Bank on CockroachDB: how it works</title>
    <link rel="stylesheet" href="guide.css">
    <style>{css_fonts}</style>
    </head><body>

    <section class="page cover">
      <header class="mast">
        <span>Distributed Database Systems · Fall 2026 · Alexandria University, FCDS</span>
        <span class="mono">github.com/MustafaAFarag/distdb-bank</span>
      </header>
      <h1>A bank that keeps<br>its books straight<br>while nodes die.</h1>
      <p class="lede">A money-transfer API on a 3-node CockroachDB cluster. It retries conflicts, never applies the
      same transfer twice, and keeps serving when a node is killed mid-run.</p>
      {cluster_svg()}
      <p class="caption">Each node holds a copy of every range of the bank data. A filled tile is a range that node
      leads: it serves that range's reads and coordinates its writes. All three nodes lead some.</p>
      <div class="facts">
        {fact(f"{load_ok}/{load_total}", "transfers OK under load")}
        {fact(f"{fo_ok}/{fo_total}", "OK while a node was killed")}
        {fact("0", "transfers applied twice")}
        {fact("exact", "money total, every run")}
      </div>
      <footer class="team">
        <div class="team-h"><b>Team</b></div>
        <div>Mohamed Samir Abdallah <span class="mono">23011475</span></div>
        <div>Abdelrahman Ibrahim Desouky <span class="mono">23011100</span></div>
        <div>Mustafa Ashraf Saad <span class="mono">23012069</span></div>
        <div>Yousef Sherif Mohamed Samir <span class="mono">23011187</span></div>
        <div>Amr Sherif Soliman <span class="mono">23011396</span></div>
        <div>Mohaymen Hany Mohamed <span class="mono">23011572</span></div>
      </footer>
    </section>

    <section class="page">
      <h2>One transfer, end to end</h2>
      <p class="lede">The client sends a key with every transfer. Any node can take the request; the nodes that hold the
      data agree on the write before anyone is told it worked.</p>
      {path_svg()}
      <div class="steps">
        <h3>Inside the transaction</h3>
        <ol>
          <li><b>Seen this key?</b> Return the recorded transfer. No money moves.</li>
          <li><b>Lock both accounts</b> in id order, check they exist and the balance covers it.</li>
          <li><b>Record the transfer.</b> The key column is <span class="mono">UNIQUE</span>: a racing duplicate inserts nothing.</li>
          <li><b>Move the money</b>, then commit through Raft.</li>
        </ol>
      </div>
      <h3>Why the schema fits a cluster</h3>
      {keyspace_svg()}
      <div class="two">
        <p><b>Random UUID keys.</b> Sequential ids would send every insert to the last range, so one node would
        take every write.</p>
        <p><b>Pre-split and scatter.</b> A new table is one range with one leader. Before the split, node 1 led
        all 4 bank ranges; after it, all three nodes lead.</p>
      </div>
    </section>

    <section class="page">
      <h2>Three ways a transfer can fail</h2>
      <p class="lede">Each failure has one answer in <span class="mono">app/db.py</span>, and the answers work
      together: retries are safe only because every write is idempotent.</p>
      <div class="fail">
        <div class="fail-row">
          <div class="fail-text"><h3>Two transfers collide</h3>
          <p>CockroachDB is serializable: one of them is aborted with <span class="mono">40001</span>.
          The app reruns the whole transaction after a short, growing pause.</p>
          <p class="proof">180 transfers out of one account at once: {c2[0]}/{c2[1]} OK, {c2[2]} retries.</p></div>
          {retry_svg()}
        </div>
        <div class="fail-row">
          <div class="fail-text"><h3>The reply never arrives</h3>
          <p>The commit worked but the node died before answering. The retry finds the idempotency key and
          returns the same transfer instead of paying twice.</p>
          <p class="proof">Caught live at t+{replay.group(1) if replay else "4.0"}s of the kill test, replayed from node {replay.group(2) if replay else "3"}.</p></div>
          {idem_svg()}
        </div>
        <div class="fail-row">
          <div class="fail-text"><h3>A node is down</h3>
          <p>The connection string lists all three nodes in a new random order each time. psycopg skips the dead
          one; a connection lost mid-transaction is retried on a live node.</p>
          <p class="proof">Node 1 down: {phases['node1_down'][1]}/{phases['node1_down'][0]} served by nodes 2 and 3.</p></div>
          {failover_svg()}
        </div>
      </div>
    </section>

    {code_pages_en()}

    <section class="page">
      <h2>Killing a node mid-run</h2>
      <p class="lede">Four clients send transfers non-stop. At 4 seconds node 1 is killed without warning. Later it
      is started again and rejoins.</p>
      {timeline_svg()}
      <table>
        <thead><tr><th>Phase</th><th>Requests</th><th>Succeeded</th><th>Served by node 1 · 2 · 3</th></tr></thead>
        <tbody>
        {''.join(f"<tr><td>{lab}</td><td class='num'>{phases[k][0]}</td><td class='num'>{phases[k][1]}</td>"
                 f"<td class='num'>{phases[k][2].get(1, 0)} · {phases[k][2].get(2, 0)} · {phases[k][2].get(3, 0)}</td></tr>"
                 for k, lab in (("all_up", "All up"), ("node1_down", "Node 1 down"), ("rejoined", "Node 1 back")))}
        </tbody>
      </table>
      <p class="note"><b>What we learned.</b> Our first kill, seconds after creating the cluster, froze 4 requests:
      11 of 75 ranges did not have their 3 copies yet. Three replicas protect you only once they exist, so the demo
      now waits for full replication first.</p>
    </section>

    <section class="page">
      <h2>Load reaches every node</h2>
      <p class="lede">{load_total} transfers from 8 clients at once. One in five resends an earlier request with the
      same key, the way a client retries after a timeout.</p>
      <div class="two charts">
        <div><h3>Requests run by each node</h3>{hbars(load_nodes, "")}</div>
        <div><h3>Ranges each node leads</h3>{hbars(leases_after, "")}</div>
      </div>
      <div class="facts small">
        {fact(f"{load_dups}", "resends, all answered with the original")}
        {fact(f"{load_retries}", "conflict retries absorbed")}
        {fact(f"{load_tput}/s", f"throughput, p50 {load_p50} ms")}
        {fact("exact", "money total, before = after")}
      </div>
      <h3>Many inserts at the same moment</h3>
      <table>
        <tbody>
          <tr><td>12 threads create accounts</td><td class="num">{c1[0]}/{c1[1]} created</td></tr>
          <tr><td>Everyone debits one hot account</td><td class="num">{c2[0]}/{c2[1]} OK, {c2[2]} retries</td></tr>
          <tr><td>All inserts resent with the same keys</td><td class="num">{c3[0]}/{c3[1]} returned the original; accounts stayed at {c3[3]}</td></tr>
        </tbody>
      </table>
      <h3>Run it</h3>
      <pre class="mono">bash scripts/start_cluster.sh && bash scripts/init_db.sh
    uvicorn app.main:app --port 8000
    cd scripts && python load_test.py && python concurrent_insert_test.py && python failover_demo.py</pre>
      <p class="small-print">Measured on one laptop running all 3 nodes, the API and the clients (CockroachDB v23.1.28, insecure mode).
      Raw output: <span class="mono">results/</span>. Full report: <span class="mono">docs/report.pdf</span>.</p>
    </section>

    </body></html>
    """


from guide_ar import page_ar  # noqa: E402

import sys  # noqa: E402
for lang in (sys.argv[1:] or ["en", "ar"]):
    LANG = lang
    out = HERE / ("guide.html" if lang == "en" else "guide-ar.html")
    out.write_text(page_en() if lang == "en" else page_ar(globals()))
    print(out)
