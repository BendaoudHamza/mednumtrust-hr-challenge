"""What every extractor returns: a document made of sections, made of paragraphs (str) and tables."""
import hashlib
import re
import unicodedata
from dataclasses import dataclass, field


def clean(text):
    """One line, without invisible characters (zero-width, direction marks, controls)."""
    return " ".join("".join(c for c in text if unicodedata.category(c) not in ("Cf", "Co", "Cn") and (c.isspace() or unicodedata.category(c) != "Cc")).split())


def sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def removed(source_id, location, kind, text):
    """A line of the sanitization report: where and how long, never what."""
    return {"source_id": source_id, "location": location, "kind": kind, "length": len(text), "hash": sha256(text)[:12]}


@dataclass
class Table:
    columns: list
    rows: list

    def __post_init__(self):
        """Makes each cell readable alone: "Idem" replaced by what it repeats, unit of the header written next to the number."""
        self.columns = [clean(c).replace("|", "/") for c in self.columns]
        rows = []
        for row in self.rows:
            cells = [clean(c).replace("|", "/") or "—" for c in row]
            for i, cell in enumerate(cells):
                if cell.lower().strip(" .") == "idem":
                    # "Idem" repeats the cell on its left; next to the row label, the only thing it can repeat is the cell above.
                    cells[i] = cells[i - 1] if i > 1 else rows[-1][i] if rows else cell
                elif re.fullmatch(r"\d[\d ]*(,\d+)?", cell):
                    cells[i] += " €" if "€" in self.columns[i] else " %" if "%" in self.columns[i] else ""
            rows.append(cells)
        self.rows = rows

    def __str__(self):
        return "\n".join("| " + " | ".join(row) + " |" for row in [self.columns, ["---"] * len(self.columns), *self.rows])


@dataclass
class Section:
    heading: str
    blocks: list
    locator: str
    page: int = None
    extraction: str = "text"


@dataclass
class Document:
    source_id: str
    doc_type: str = "html"
    sections: list = field(default_factory=list)
    removed: list = field(default_factory=list)
    meta: dict = field(default_factory=dict)        # what the document says about itself: reference, version, modified, banner
