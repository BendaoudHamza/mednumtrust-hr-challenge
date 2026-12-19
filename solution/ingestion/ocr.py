"""Tesseract (French) on the two documents without a text layer: the signed scan and the org chart.

The scan is straightened, cleaned and read in two steps: each cell of the table alone, then the rest of the page.
The org chart is read box by box: read as a whole, the lines of neighbouring boxes are mixed and the titles wider than their box are cut.
"""
import hashlib
import io
import os
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import pymupdf
import pytesseract
from PIL import Image, ImageChops, ImageDraw, ImageFilter

from . import pdf
from .model import Document, Section, Table, clean

ENGINE = "ocr_tesseract"
BUILT_WITH = "5.5.3 fra:eac01c1d"       # what made the committed files: update it with them
SCAN_SIZE = {"RH-Accords/Accord_Mutuelle_Prevoyance_2025_SCAN.pdf": 591968}
INK = 140                   # darker than that is text. At 110 the thin strokes were lost: "de" read "ce", commas gone
_WINDOWS = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
_NOT_FINISHED = re.compile(r"\b(du|de|des|la|le|les|et|au|aux|par|sur|en|à)$")


@lru_cache(maxsize=1)
def available():
    """Is Tesseract there, with its French model?"""
    pytesseract.pytesseract.tesseract_cmd = os.getenv("TESSERACT_CMD") or shutil.which("tesseract") or _WINDOWS
    try:
        return "fra" in pytesseract.get_languages()
    except (pytesseract.TesseractNotFoundError, OSError):
        return False


def version():
    """"5.5.3 fra:1a2b3c4d" (Tesseract, French model), or None without them. Another one may read a few characters differently."""
    if not available():
        return None
    listed = subprocess.run([pytesseract.pytesseract.tesseract_cmd, "--list-langs"], capture_output=True, text=True)
    folder = re.search(r'"(.+)"', listed.stdout + listed.stderr)
    model = Path(folder.group(1)) / "fra.traineddata" if folder else Path("fra.traineddata")
    digest = hashlib.sha256(model.read_bytes()).hexdigest()[:8] if model.is_file() else "unknown"
    return ".".join(map(str, pytesseract.get_tesseract_version().release[:3])) + f" fra:{digest}"


def _read(image, psm):
    return pytesseract.image_to_string(image, lang="fra", config=f"--psm {psm} --dpi 300").replace("’", "'").replace("‘", "'")


def _read_all(images, psm):
    """Same order as the images. Each call starts a process, so four at a time, with one thread each."""
    os.environ.setdefault("OMP_THREAD_LIMIT", "1")
    with ThreadPoolExecutor(4) as pool:
        return list(pool.map(lambda image: _read(image, psm), images))


def original_bytes(path, source_id):
    """The scan as committed: Git on Windows may have changed the line ends of the working copy. Nothing is written to disk."""
    expected = SCAN_SIZE.get(source_id)
    blob = subprocess.run(["git", "cat-file", "blob", f"HEAD:./{path.name}"], cwd=path.parent, capture_output=True).stdout if shutil.which("git") else b""
    for data in (blob, path.read_bytes()):
        if len(data) == expected or (expected is None and data):
            return data
    raise ValueError(f"{source_id}: expected {expected} bytes, the file is damaged")


def _images(document):
    for page in document:
        for info in page.get_images():
            yield page.number + 1, Image.open(io.BytesIO(document.extract_image(info[0])["image"]))


# ---------------------------------------------------------------- scan
def _straighten(image):
    """Rotation that makes the lines of text the sharpest: the mean darkness of the rows changes the most from one row to the next."""
    small = image.resize((image.width // 3, image.height // 3), Image.Resampling.BOX)

    def sharpness(angle):
        rows = small.rotate(angle, Image.Resampling.BILINEAR, fillcolor=255).resize((1, small.height), Image.Resampling.BOX).tobytes()
        return sum((a - b) ** 2 for a, b in zip(rows, rows[1:]))

    best = max((n / 10 for n in range(-30, 31)), key=sharpness)
    best = max((best + n / 50 for n in range(-5, 6)), key=sharpness)
    return image.rotate(best, Image.Resampling.BICUBIC, fillcolor=255), best


def _lines(binary, share):
    """Positions of the horizontal lines that cover at least `share` of the width."""
    thick = binary.filter(ImageFilter.MinFilter(5))
    data, width, found = thick.tobytes(), thick.width, []
    for y in range(thick.height):
        if max(map(len, data[y * width:(y + 1) * width].split(b"\xff"))) >= share * width:
            if found and y - found[-1][-1] <= 3:
                found[-1].append(y)
            else:
                found.append([y])
    return [(ys[0] + ys[-1]) // 2 for ys in found]


def _grid(image, binary):
    """-> (Table, box on the page) for the table with drawn borders, or None."""
    ys = _lines(binary, 0.5)
    if len(ys) < 3:
        return None
    band = binary.crop((0, ys[0], binary.width, ys[-1])).transpose(Image.Transpose.TRANSPOSE)
    xs = _lines(band, 0.6)
    cells = [image.crop((x0 + 8, y0 + 6, x1 - 6, y1 - 4)).resize(((x1 - x0 - 14) * 2, (y1 - y0 - 10) * 2), Image.Resampling.LANCZOS)
             for y0, y1 in zip(ys, ys[1:]) for x0, x1 in zip(xs, xs[1:])]
    texts, width = [clean(t) for t in _read_all(cells, 7)], len(xs) - 1
    rows = [texts[i:i + width] for i in range(0, len(texts), width)]
    return Table(rows[0], rows[1:]), (xs[0] - 8, ys[0] - 8, xs[-1] + 8, ys[-1] + 8)


def _scan(document, source_id):
    doc = Document(source_id, "scan")
    doc.meta["angles"] = []
    for number, image in _images(document):
        image, angle = _straighten(image.convert("L").filter(ImageFilter.MedianFilter(3)))
        doc.meta["angles"].append(angle)
        binary = image.point(lambda v: 0 if v < INK else 255)
        grid = _grid(image, binary)
        parts = [(binary, None)]
        if grid:
            table, (_, top, _, bottom) = grid
            parts = [(binary.crop((0, 0, binary.width, top)), table), (binary.crop((0, bottom, binary.width, binary.height)), None)]
        for text, (_, table) in zip(_read_all([part for part, _ in parts], 6), parts):
            for line in map(clean, text.splitlines()):
                _add_line(doc, line, number)
            if table:
                doc.sections[-1].blocks.append(table)
    return doc


def _add_line(doc, line, page):
    if not re.search(r"[^\W\d_]{3}|\d", line) or re.fullmatch(r"\W*(MEDNUM)?\W*TRUST\W*", line):       # specks and logo
        return
    if re.match(r"Article \d+ - ", line) or not doc.sections:
        doc.sections.append(Section(line, [], f"p. {page}, {line}", page, ENGINE))
        return
    blocks = doc.sections[-1].blocks
    if blocks and isinstance(blocks[-1], str) and not re.search(r"[.;:]$", blocks[-1]) and not re.match(r"- |Pour l", line):
        blocks[-1] += " " + line
    else:
        blocks.append(line)


# ---------------------------------------------------------------- org chart
def _boxes(image):
    """Filled boxes, row by row: [[(x0, y0, x1, y1)]]. Found on a reduced copy: light but not white pixels that touch each other."""
    step = 10
    small = image.resize((image.width // step, image.height // step), Image.Resampling.NEAREST)
    filled = {(x, y) for y in range(small.height) for x in range(small.width)
              if min(p := small.getpixel((x, y))) > 190 and max(p) - min(p) >= 12}
    boxes = []
    while filled:
        todo, seen = [filled.pop()], []
        while todo:
            x, y = todo.pop()
            seen.append((x, y))
            for near in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if near in filled:
                    filled.remove(near)
                    todo.append(near)
        xs, ys = [x for x, _ in seen], [y for _, y in seen]
        if max(xs) - min(xs) > 20 and max(ys) - min(ys) > 5:
            boxes.append((min(xs) * step, min(ys) * step, (max(xs) + 1) * step, (max(ys) + 1) * step))
    rows = []
    for box in sorted(boxes, key=lambda b: (b[1], b[0])):
        if rows and box[1] - rows[-1][0][1] < 3 * step:
            rows[-1].append(box)
        else:
            rows.append([box])
    return [sorted(row) for row in rows]


def _ink(image):
    """Dark text on white, 1.5 times larger: the only size, of four tried, that reads the whole chart (x2: "ia" read "la", x3: "ï" read "i").

    The blue of the borders and of the lines disappears with the light colours.
    """
    darkest = ImageChops.lighter(ImageChops.lighter(*image.split()[:2]), image.split()[2])
    return darkest.point(lambda v: max(0, min(255, (v - 60) * 4))).resize((image.width * 3 // 2, image.height * 3 // 2), Image.Resampling.LANCZOS)


def _chart(image, page):
    """-> sections of the chart: one line per box, "- title : line ; line"; the text between the rows of boxes gives headings and notes."""
    image = image.convert("RGB")
    rows = _boxes(image)
    sections = [Section("Organigramme : direction et départements", [], "", page, ENGINE)]

    def outside(top, bottom):
        strip = image.crop((0, top, image.width, bottom))
        if bottom - top < 20 or _ink(strip).getextrema()[0] > 60:
            return []
        framed = Image.new("RGB", (strip.width, strip.height + 40), "white")
        framed.paste(strip, (0, 20))
        return [t for t in map(clean, _read(_ink(framed), 6).splitlines()) if len(re.findall(r"[^\W\d_]{3,}", t)) >= 3]

    for n, row in enumerate(rows):
        if n:
            for heading in outside(max(b[3] for b in rows[n - 1]) + 10, min(b[1] for b in row) - 10):
                sections.append(Section(heading, [], "", page, ENGINE))
        lines, crops = [], []
        for x0, y0, x1, y1 in row:
            crops.append(Image.new("RGB", (x1 - x0 + 70, y1 - y0 + 40), "white"))
            crops[-1].paste(image.crop((x0, y0, x1 + 30, y1)), (20, 20))        # a title may be wider than its box
        for read in _read_all(map(_ink, crops), 6):
            texts = []
            for text in filter(None, map(clean, read.splitlines())):
                if len(texts) > 1 and (text[0].islower() or _NOT_FINISHED.search(texts[-1])):
                    texts[-1] += " " + text
                else:
                    texts.append(text)
            lines.append(f"- {texts[0]} : {' ; '.join(texts[1:])}")
        sections[-1].blocks.append("\n".join(lines))
    sections[-1].blocks += outside(max(b[3] for b in rows[-1]) + 10, image.height)
    for s in sections:
        s.locator = f"p. {page}, {s.heading}"
    return sections


def extract(path, source_id, file_type):
    if not available():
        raise RuntimeError("Tesseract with the French model is required: install it, set TESSERACT_CMD, or use --no-ocr")
    data = original_bytes(path, source_id)
    with pymupdf.open(stream=data, filetype="pdf") as document:
        if file_type == "pdf-scan":
            return _scan(document, source_id)
        doc = pdf.extract(data, source_id)
        doc.doc_type = "image"
        page, image = max(_images(document), key=lambda i: i[1].width)
        doc.sections += _chart(image, page)
        return doc
