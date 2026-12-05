"""Builds per-chapter contact sheets of the extracted question images for visual review.
Run:  py tools/sheets.py OUTPUT_DIR"""
import json, pathlib, re, sys
from PIL import Image, ImageDraw

ROOT = pathlib.Path(__file__).resolve().parent.parent
out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "_sheets")
out.mkdir(exist_ok=True)
data = json.loads(re.sub(r"^window.QUIZ_DATA = |;\s*$", "", (ROOT / "js" / "data.js").read_text(encoding="utf-8")))
for c in data:
    ims = [Image.open(ROOT / q["img"]) for q in c["questions"]]
    ims = [im.resize((int(im.width * .5), int(im.height * .5))) for im in ims]
    rows = [ims[i:i + 2] for i in range(0, len(ims), 2)]
    sheet = Image.new("RGB", (1160, sum(max(i.height for i in r) + 14 for r in rows)), "white")
    dr = ImageDraw.Draw(sheet)
    y = 0
    for r in rows:
        for j, im in enumerate(r):
            sheet.paste(im, (j * 580, y))
            dr.rectangle([j * 580, y, j * 580 + im.width, y + im.height], outline="red")
        y += max(i.height for i in r) + 14
    sheet.save(out / f"sheet_{c['chapter']:02d}.png")
print("sheets in", out)
