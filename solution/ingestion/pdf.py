"""PDF with a text layer. Each span is read with its size, colour and position: hidden ones are removed and reported."""
import re

import pymupdf

from .model import Document, Section, Table, clean, removed

HEADER, FOOTER = 50, 50                 # points: margins of the repeated header (logo, title, reference) and footer
WRAP = 12                               # a table line closer than that to the previous one belongs to the same row


def _spans(page, source_id, report):
    """Visible spans of the page: (x, y, size, text). White or tiny text goes to the report."""
    for block in page.get_text("dict", sort=True)["blocks"]:
        for line in block.get("lines", ()):
            hidden = {}
            for span in line["spans"]:
                colour = span["color"]
                white = min(colour >> 16 & 255, colour >> 8 & 255, colour & 255) >= 235 or span.get("alpha", 255) < 25
                if not span["text"].strip():
                    continue
                if white or span["size"] < 3:
                    hidden.setdefault("white_text" if white else "tiny_text", []).append(span["text"])
                else:
                    yield span["bbox"][0], span["bbox"][1], round(span["size"], 1), span["text"]
            for kind, texts in hidden.items():
                report.append(removed(source_id, f"page {page.number + 1}, x={line['bbox'][0]:.0f} y={line['bbox'][1]:.0f}", kind, "".join(texts).strip()))


def _table(cells):
    """cells: [(x, y, text)]. The first row gives the columns."""
    rows, last = [], None
    for x, y, text in sorted(cells, key=lambda c: (round(c[1]), c[0])):
        if last is None or y - last > WRAP:
            rows.append([])
        rows[-1].append((x, text))
        last = y
    columns = sorted({round(x) for x, _ in rows[0]})
    grid = []
    for row in rows:
        line = [[] for _ in columns]
        for x, text in row:
            line[min(range(len(columns)), key=lambda i: abs(columns[i] - x))].append(text)
        grid.append([" ".join(parts) for parts in line])
    return Table(grid[0], grid[1:])


def extract(data, source_id):
    doc = Document(source_id, "pdf")
    title, cells, last = "", [], None       # last: (kind, y) of the previous line

    def section():
        if not doc.sections:
            doc.sections.append(Section(title, [], "", page.number + 1))
        return doc.sections[-1]

    def flush():
        if cells:
            section().blocks.append(_table(cells))
            cells.clear()

    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        for page in pdf:
            last = None
            for x, y, size, text in _spans(page, source_id, doc.removed):
                text = clean(text)
                if y < HEADER or y > page.rect.height - FOOTER:
                    found = re.match(r"([A-Z]{2,}-[A-Z]+-[\d-]+)(?: v(\S+))?$", text)
                    if found:
                        doc.meta["reference"], doc.meta["version"] = found.groups()
                    continue
                if size < 9:
                    cells.append((x, y, text))
                    last = None
                    continue
                flush()
                if size > 15:
                    title = f"{title} {text}".strip()
                elif size > 11:
                    if last and last[0] == "heading" and not re.match(r"\d+\.", text):
                        doc.sections[-1].heading += " " + text
                    else:
                        doc.sections.append(Section(text, [], "", page.number + 1))
                    last = ("heading", y)
                else:
                    blocks = section().blocks
                    if last and last[0] == "body" and y - last[1] < 1.6 * size and blocks:
                        blocks[-1] += " " + text
                    else:
                        blocks.append(text)
                    last = ("body", y)
            flush()
    for s in doc.sections:
        s.locator = f"p. {s.page}, {s.heading}"
    return doc
