"""Writes the corpus for the retrieval:  python -m ingestion.build [--out DIR] [--no-ocr]

Reads only the documents listed in sharepoint_manifest.json. Same input, same bytes: no clock, no random order.
"""
import argparse
import json
import os
import re
from pathlib import Path

from core import corpus

from . import chunking, ocr, pages, pdf
from .model import sha256

OUT = Path(os.getenv("INGESTION_OUT_DIR", Path(__file__).resolve().parent / "out"))
MONTHS = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()
_DATE = r"1er (" + "|".join(MONTHS) + r") (\d{4})"
_IN_FORCE = re.compile(r"entr[ée]e en vigueur\s*(?:le|:)?\s*" + _DATE, re.I)
_FUTURE = re.compile(r"(?:au|à compter du|à partir du) " + _DATE, re.I)


def effective_from(doc, modified):
    """The date the document states, or None: "Entrée en vigueur : 1er mars 2026", or measures "au 1er janvier 2027" announced before that day."""
    text = "\n".join(str(b) for s in doc.sections for b in s.blocks)
    for pattern in (_IN_FORCE, _FUTURE):
        for month, year in pattern.findall(text):
            date = f"{year}-{MONTHS.index(month.lower()) + 1:02d}-01"
            if pattern is _IN_FORCE or date > modified:
                return date
    return None


def superseded_by(entry, known):
    """The notes of the manifest are never copied: only the path of a document we know is taken from them."""
    found = re.search(r"superseded by (\S+)", entry.get("notes") or "", re.I)
    path = found and found.group(1).rstrip(".,;")
    return path if path in known else None


def extract(entry):
    source = entry["source_id"]
    path = corpus.CORPUS / corpus.check(source)
    if entry["file_type"] == "html":
        return pages.extract(path.read_text(encoding="utf-8"), source)
    if entry["file_type"] == "pdf":
        return pdf.extract(path.read_bytes(), source)
    return ocr.extract(path, source, entry["file_type"])


def lines_of(entry, doc, known):
    """-> (chunks, tables) of one document, ready to be written."""
    for name in ("modified", "version"):
        said = doc.meta.get(name)
        if said and said != entry[name]:
            raise ValueError(f"{entry['source_id']}: {name} is {said} in the document and {entry[name]} in the manifest")
    status = "archived" if doc.meta.get("archived") or entry["status"] == "archived" else "published"
    reference = doc.meta.get("reference")
    common = {"source_id": entry["source_id"], "title": entry["title"] + (f" ({reference})" if reference else ""), "lang": entry["language"], "version": entry["version"],
              "doc_type": doc.doc_type, "modified": entry["modified"], "status": status, "superseded_by": superseded_by(entry, known),
              "effective_from": effective_from(doc, entry["modified"])}
    chunks, tables = [], []
    for strategy, cut in chunking.STRATEGIES.items():
        cuts = cut(doc)
        ids = [f"{entry['source_id']}#{strategy}-{n:03d}" for n in range(1, len(cuts) + 1)]
        for i, c in enumerate(cuts):
            table = c.pop("table")
            line = {"chunk_id": ids[i], "strategy": strategy, "position": i + 1, **common, **c, "prev_chunk_id": ids[i - 1] if i else None,
                    "next_chunk_id": ids[i + 1] if i + 1 < len(ids) else None, "n_tokens": chunking.n_tokens(c["text"]), "content_hash": sha256(c["text"])}
            chunks.append({k: v for k, v in line.items() if v is not None})
            if table:
                data = json.dumps([table.columns, table.rows], ensure_ascii=False)
                line = {"table_id": ids[i], "source_id": entry["source_id"], "locator": c["locator"], "page": c["page"], "title": f"{common['title']} - {c['section']}",
                        "status": status, "superseded_by": common["superseded_by"], "effective_from": common["effective_from"], "columns": table.columns, "rows": table.rows,
                        "content_hash": sha256(data)}
                tables.append({k: v for k, v in line.items() if v is not None})
    return chunks, tables


def run(out=OUT, with_ocr=True):
    """-> {file name: number of lines}"""
    manifest = json.loads((corpus.CORPUS / "sharepoint_manifest.json").read_text(encoding="utf-8"))
    known = {m["source_id"] for m in manifest}
    files = {"chunks.jsonl": [], "structured_tables.jsonl": [], "sanitization_report.jsonl": []}
    for entry in sorted(manifest, key=lambda m: m["source_id"]):
        if entry["file_type"] not in ("html", "pdf") and not with_ocr:
            continue
        doc = extract(entry)
        chunks, tables = lines_of(entry, doc, known)
        for rows, new in zip(files.values(), (chunks, tables, doc.removed)):
            rows.extend(new)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    for name, rows in files.items():
        with open(out / name, "w", encoding="utf-8", newline="\n") as file:
            file.writelines(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    return {name: len(rows) for name, rows in files.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--no-ocr", action="store_true", help="skip the scan and the org chart")
    args = parser.parse_args()
    print(run(args.out, not args.no_ocr))
