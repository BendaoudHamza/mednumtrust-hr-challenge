"""Two ways to cut a document. Both return dicts: text, section, locator, page, is_table, extraction, table (the Table of a table chunk)."""
from .model import Table

MAX_SECTION = 2000          # characters, about 500 tokens: a longer section is split between two blocks
CHARS_PER_TOKEN = 4         # estimate for French; the real number depends on the tokenizer of the embedding model
FIXED_CHARS = 400 * CHARS_PER_TOKEN
OVERLAP_CHARS = 60 * CHARS_PER_TOKEN


def n_tokens(text):
    return -(-len(text) // CHARS_PER_TOKEN)


def _windows(text, size, overlap):
    """Windows cut on spaces: [(start, end)]. Each one starts `overlap` characters before the end of the previous one."""
    found, start = [], 0
    while True:
        end = len(text) if start + size >= len(text) else max(text.rfind(" ", start, start + size), text.rfind("\n", start, start + size))
        if end <= start + overlap:              # one very long word: cut it
            end = min(len(text), start + size)
        found.append((start, end))
        if end == len(text):
            return found
        back = end - overlap
        start = max(text.rfind(" ", start, back), text.rfind("\n", start, back), start) + 1


def by_section(doc):
    """One chunk per section, with its paragraphs, its table and its notes. A table is never cut, and there is at most one per chunk."""
    chunks = []
    for s in doc.sections:
        groups, size = [[]], 0
        for block in s.blocks:
            parts = [block]
            if isinstance(block, str) and len(block) > MAX_SECTION:
                parts = [block[a:b].strip() for a, b in _windows(block, MAX_SECTION, OVERLAP_CHARS)]
            for part in parts:
                second_table = isinstance(part, Table) and any(isinstance(b, Table) for b in groups[-1])
                if groups[-1] and (size + len(str(part)) > MAX_SECTION or second_table):
                    groups.append([])
                    size = 0
                groups[-1].append(part)
                size += len(str(part)) + 1
        for n, group in enumerate(filter(None, groups), 1):
            table = next((b for b in group if isinstance(b, Table)), None)
            chunks.append({"text": "\n".join(map(str, group)), "section": s.heading, "page": s.page, "is_table": table is not None, "extraction": s.extraction,
                           "locator": s.locator + (f" ({n}/{len(groups)})" if len(groups) > 1 else ""), "table": table})
    return chunks


def fixed(doc):
    """Windows of about 400 tokens with 15 % overlap over the whole text, headings included. May cut a table: that is what we compare."""
    text, marks = "", []                        # marks: (start of the block, section, is it a table)
    for s in doc.sections:
        for block in [f"## {s.heading}", *s.blocks]:
            marks.append((len(text), s, isinstance(block, Table)))
            text += f"{block}\n"
    text = text.rstrip()
    chunks = []
    for start, end in _windows(text, FIXED_CHARS, OVERLAP_CHARS):
        inside = [m for m, after in zip(marks, marks[1:] + [(len(text) + 1, None, None)]) if m[0] < end and after[0] > start + 1]
        first = next((m for m in inside if m[2]), inside[0])        # cited as: the section of its table, or its first section
        chunks.append({"text": text[start:end].strip(), "section": first[1].heading, "page": first[1].page, "is_table": first[2],
                       "extraction": first[1].extraction, "locator": first[1].locator, "table": None})
    return chunks


STRATEGIES = {"section": by_section, "fixed": fixed}
