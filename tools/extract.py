"""Extracts every textbook MCQ (question + 4 options) as an image, plus the answer key.
Source: Tamil Nadu State Board, Class 12 Mathematics (English medium), Volumes 1 and 2.
Run:  py tools/extract.py      (requires PyMuPDF)
Writes ../questions/*.png and ../js/data.js
"""
import json, pathlib, re
import pymupdf
from PIL import Image, ImageDraw, ImageOps

ROOT = pathlib.Path(__file__).resolve().parent.parent
QDIR = ROOT / "questions"
QDIR.mkdir(exist_ok=True)
BOOKS = [
    (1, r"C:\Class12\Class_12_Mathematics_English_Volume_1_2025_Edition-www.tntextbooks.in.pdf"),
    (2, r"C:\Class12\Class_12_Mathematics_English_Volume_2.pdf"),
]
CHAPTERS = {
    1: "Applications of Matrices and Determinants", 2: "Complex Numbers", 3: "Theory of Equations",
    4: "Inverse Trigonometric Functions", 5: "Two Dimensional Analytical Geometry – II",
    6: "Applications of Vector Algebra", 7: "Applications of Differential Calculus",
    8: "Differentials and Partial Derivatives", 9: "Applications of Integration",
    10: "Ordinary Differential Equations", 11: "Probability Distributions", 12: "Discrete Mathematics",
}
ZOOM = 2.2
NUM = re.compile(r"^\s*(\d{1,2})\.\s*$")
LINE_NUM = re.compile(r"^\s*(\d{1,2})(?:\.(?:\s|$)|\t)")
OPT = re.compile(r"\(\s*[1-4]\s*\)")
STOP = re.compile(r"^(SUMMARY|Summary|ICT CORNER|ICT Corner|EXERCISE|Answers)\b")
FURNITURE = re.compile(r"\.indd|\d{2}-\d{2}-\d{4}|XII\s*-\s*Mathematics|www\.|tntextbooks")


FOOT = 0.909  # running footer (page number, chapter title) starts below this fraction of the height


def spans(page):
    for b in page.get_text("dict")["blocks"]:
        for l in b.get("lines", []):
            for s in l["spans"]:
                if s["text"].strip():
                    yield s


_boxes = {}


def boxes(page):
    """Bounding boxes of all body content (text + vector drawings), excluding header/footer bands."""
    key = (id(page.parent), page.number)
    if key not in _boxes:
        H, W = page.rect.height, page.rect.width
        out = [pymupdf.Rect(s["bbox"]) for s in spans(page) if not FURNITURE.search(s["text"])]
        for d in page.get_drawings():
            r = d["rect"]
            if r.width < 0.95 * W and r.height < 0.6 * H:
                out.append(pymupdf.Rect(r))
        _boxes[key] = [r for r in out if 0.05 * H < r.y0 and r.y0 < FOOT * H]
    return _boxes[key]


def qr_boxes(page):
    """Embedded QR-code pictures (small squares) — not part of any question."""
    out = []
    for im in page.get_image_info():
        r = pymupdf.Rect(im["bbox"])
        if 40 < r.width < 130 and abs(r.width - r.height) < 6:
            out.append(r)
    return out


INK_Z = 2  # pixels per point for the ink profile
_ink = {}


def ink(page):
    """Per pixel-row flag: does this row contain printed ink (body area, QR codes ignored)?"""
    key = (id(page.parent), page.number)
    if key not in _ink:
        W = page.rect.width
        clip = pymupdf.Rect(70, 0, W - 40, page.rect.height)
        pix = page.get_pixmap(matrix=pymupdf.Matrix(INK_Z, INK_Z), clip=clip, colorspace=pymupdf.csGRAY, alpha=False)
        img = Image.frombytes("L", (pix.width, pix.height), pix.samples)
        draw = ImageDraw.Draw(img)
        for q in qr_boxes(page):
            draw.rectangle([(q.x0 - 72) * INK_Z, (q.y0 - 2) * INK_Z, (q.x1 - 68) * INK_Z, (q.y1 + 2) * INK_Z], fill=255)
        dark = img.point(lambda v: 255 if v < 170 else 0)
        rows = []
        for r in range(img.height):
            rows.append(dark.crop((0, r, img.width, r + 1)).getbbox() is not None)
        _ink[key] = rows
    return _ink[key]


def cut_before(page, y_from, y_n):
    """Cut between question n and whatever is above it: the middle of the widest white band that lies
    below the previous question's last option row (or y_from) and above question n's number."""
    rows, Z = ink(page), INK_Z
    lo = y_from
    for l in lines(page):
        if y_from - 1 <= l["y"] < y_n - 4 and OPT.search(l["text"]):
            lo = max(lo, l["base"])
    a, b = int(lo * Z) + 1, int((y_n + 4) * Z)
    best, run_start = None, None
    for r in range(a, min(b, len(rows)) + 1):
        if r < b and not rows[r]:
            if run_start is None:
                run_start = r
        elif run_start is not None:
            if best is None or r - run_start > best[1] - best[0]:
                best = (run_start, r)
            run_start = None
    if best is None:
        return lo if lo > y_from else y_n - 3
    return (best[0] + best[1]) / 2 / Z


def ink_bottom(page, y_from, y_to):
    """Just below the last inked row between y_from and y_to."""
    rows, Z = ink(page), INK_Z
    for r in range(min(int(y_to * Z), len(rows)) - 1, int(y_from * Z), -1):
        if rows[r]:
            return (r + 1) / Z + 3
    return y_from


def content_box(page):
    """Vertical extent of the page body (without running header/footer)."""
    rows, Z, H = ink(page), INK_Z, page.rect.height
    body = [r for r in range(int(0.05 * H * Z), int(FOOT * H * Z)) if rows[r]]
    if not body:
        return 0.08 * H, 0.88 * H
    return body[0] / Z - 2, (body[-1] + 1) / Z + 3


def find_mcq_starts(doc):
    out = []
    for i, page in enumerate(doc):
        for s in spans(page):
            if re.search(r"Choose the (correct|most suitable)", s["text"], re.I):
                heads = [t for t in spans(page) if re.match(r"EXERCISE\s+\d+\.\d+", t["text"].strip())
                         and t["bbox"][1] < s["bbox"][1]]
                if not heads:
                    continue
                ex = re.search(r"(\d+\.\d+)", max(heads, key=lambda t: t["bbox"][1])["text"]).group(1)
                # baseline of the instruction (it may wrap onto a second line ending in "alternatives :")
                base = max([l["base"] for l in lines(page) if s["bbox"][1] - 1 <= l["y"] < s["bbox"][1] + 20
                            and re.search(r"Choose|alternative|answer", l["text"], re.I)] + [s["origin"][1]])
                out.append((ex, i, base + 1))
                break
    return out


def lines(page):
    """Text lines as dicts {text, x, y, size} (spans of one line joined)."""
    for b in page.get_text("dict")["blocks"]:
        for l in b.get("lines", []):
            ss = [s for s in l["spans"] if s["text"].strip()]
            if ss:
                yield {"text": "".join(s["text"] for s in l["spans"]), "x": ss[0]["bbox"][0], "y": ss[0]["bbox"][1],
                       "size": max(s["size"] for s in ss), "base": max(s["origin"][1] for s in ss)}


def collect_questions(doc, page_i, y0):
    """Ordered markers [(n, page, y)] for 1..N after the instruction line, and the end position."""
    markers, expect, p, start_y = [], 1, page_i, y0
    end = None
    while p < len(doc) and end is None:
        page = doc[p]
        items = sorted(lines(page), key=lambda s: (round(s["y"]), s["x"]))
        for s in items:
            y = s["y"]
            if y < start_y:
                continue
            m = LINE_NUM.match(s["text"])
            if m and s["x"] < 125 and int(m.group(1)) == expect:
                markers.append((expect, p, y))
                expect += 1
            elif markers and STOP.match(s["text"].strip()) and s["size"] > 11:
                end = (p, y, True)
                break
        if end is None:
            if p > page_i and not any(mp == p for _, mp, _ in markers):
                end = (p - 1, content_box(doc[p - 1])[1], False)
                break
            p += 1
            start_y = 0
    if end is None:
        end = (len(doc) - 1, content_box(doc[-1])[1], False)
    return markers, end


def regions(doc, markers, end, instr_y):
    """[(start, stop)] page positions for every question, cut at the bottom edge of its content."""
    cuts = []  # cuts[k] = position where question k starts
    for k, (n, p, y) in enumerate(markers):
        if k == 0:
            y_from = instr_y
        else:
            pp, py = markers[k - 1][1], markers[k - 1][2]
            y_from = py if pp == p else content_box(doc[p])[0]
        c = cut_before(doc[p], y_from, y)
        cuts.append((p, c))
    ep, ey, stopped = end
    if stopped:
        lp, ly = markers[-1][1], markers[-1][2]
        last = (ep, ink_bottom(doc[ep], ly if lp == ep else content_box(doc[ep])[0], ey - 1))
    else:
        last = (ep, ey)
    return [(cuts[k], cuts[k + 1] if k + 1 < len(cuts) else last) for k in range(len(cuts))]


def crop(doc, a, b):
    """Image parts (PIL) from position a=(page,y) to b=(page,y), split across pages."""
    parts = []
    (pa, ya), (pb, yb) = a, b
    for p in range(pa, pb + 1):
        page = doc[p]
        top, bottom = content_box(page)
        y1 = ya if p == pa else top
        y2 = yb if p == pb else bottom
        if y2 - y1 < 6:
            continue
        clip = pymupdf.Rect(70, y1, page.rect.width - 40, y2)
        pix = page.get_pixmap(matrix=pymupdf.Matrix(ZOOM, ZOOM), clip=clip, alpha=False)
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        draw = ImageDraw.Draw(img)
        for q in qr_boxes(page):
            if q.intersects(clip):
                draw.rectangle([(q.x0 - clip.x0 - 2) * ZOOM, (q.y0 - clip.y0 - 2) * ZOOM,
                                (q.x1 - clip.x0 + 2) * ZOOM, (q.y1 - clip.y0 + 2) * ZOOM], fill="white")
        parts.append(img)
    return parts


def stack(parts):
    if len(parts) == 1:
        return parts[0]
    out = Image.new("RGB", (max(p.width for p in parts), sum(p.height for p in parts)), "white")
    y = 0
    for p in parts:
        out.paste(p, (0, y))
        y += p.height
    return out


def trim(img):
    """Remove empty margins (keeps a small border)."""
    box = ImageOps.invert(img.convert("L")).point(lambda v: 255 if v > 55 else 0).getbbox()
    if not box:
        return img
    return img.crop((max(0, box[0] - 12), 0, min(img.width, box[2] + 16), min(img.height, box[3] + 10)))


def answer_keys(doc):
    """{'1.8': {1: 2, 2: 3, ...}} from the answer grids at the back of the book.
    A grid is rows of question numbers followed by the same count of (k) answers."""
    keys = {}
    text = "\n".join(doc[i].get_text() for i in range(int(len(doc) * 0.85), len(doc)))
    parts = re.split(r"\n\s*(?:Exercise|EXERCISE)\s+(\d+\.\d+)\s*\n", text)
    for k in range(1, len(parts), 2):
        ex, body = parts[k], parts[k + 1]
        nums, ans, res, started = [], [], {}, False
        for raw in body.split("\n"):
            t = raw.strip()
            if not t or t in ("Q", "A") or re.fullmatch(r"[-–—]+", t):
                continue
            m_ans = re.fullmatch(r"\(\s*([1-4])\s*\)", t)
            m_num = re.fullmatch(r"\d{1,2}", t)
            if m_num:
                if ans:
                    res.update(zip(nums, ans))
                    nums, ans = [], []
                nums.append(int(t))
                started = True
            elif m_ans and started:
                ans.append(int(m_ans.group(1)))
            elif started:
                break
            elif not re.match(r"Choose", t):
                break
        res.update(zip(nums, ans))
        if res and sorted(res) == list(range(1, len(res) + 1)) and len(res) >= 5:
            keys[ex] = res
    return keys


def main():
    data = []
    for vol, path in BOOKS:
        doc = pymupdf.open(path)
        keys = answer_keys(doc)
        for ex, page_i, y0 in find_mcq_starts(doc):
            ch = int(ex.split(".")[0])
            markers, end = collect_questions(doc, page_i, y0)
            regs = regions(doc, markers, end, y0)
            key = keys.get(ex, {})
            qs = []
            for k, (n, p, y) in enumerate(markers):
                img = trim(stack(crop(doc, *regs[k])))
                name = f"c{ch:02d}_q{n:02d}.png"
                img.save(str(QDIR / name), optimize=True)
                qs.append({"n": n, "img": "questions/" + name, "page": p + 1, "w": img.width, "h": img.height,
                           "answer": key.get(n)})
            missing = [q["n"] for q in qs if not q["answer"]]
            print(f"Vol {vol} Ex {ex}: {len(qs)} questions, key {len(key)}, missing answers {missing}")
            data.append({"chapter": ch, "title": CHAPTERS[ch], "exercise": ex, "volume": vol, "questions": qs})
    data.sort(key=lambda c: c["chapter"])
    (ROOT / "js" / "data.js").write_text("window.QUIZ_DATA = " + json.dumps(data, ensure_ascii=False, indent=1) + ";\n",
                                          encoding="utf-8")
    print("total", sum(len(c["questions"]) for c in data))


if __name__ == "__main__":
    main()








