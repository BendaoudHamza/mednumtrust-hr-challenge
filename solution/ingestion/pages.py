"""Intranet pages. Only <main class="content"> is read; what the browser does not show is removed and reported."""
import re

from bs4 import BeautifulSoup, Comment, NavigableString, Tag

from .model import Document, Section, Table, clean, removed

_HIDING = re.compile(r"display\s*:\s*none|visibility\s*:\s*(hidden|collapse)|(?<![-\w])opacity\s*:\s*0(?![.\d])|"
                     r"font-size\s*:\s*[0-2](\.\d+)?(px|pt)?\s*(;|$|!)|(left|top|text-indent)\s*:\s*-\d{3,}", re.I)
_WHITE = re.compile(r"(?<![-\w])color\s*:\s*(#f{3}\b|#f{6}\b|white\b|transparent\b|rgba?\(\s*255\s*,\s*255\s*,\s*255)", re.I)
_FURNITURE = {"nav", "aside", "header", "footer", "form", "button"}


def _path(node):
    parts = []
    while node is not None and node.parent is not None:
        same = [s for s in node.parent.find_all(node.name, recursive=False)] if node.name else []
        parts.append(node.name + (f"[{next(i for i, s in enumerate(same, 1) if s is node)}]" if len(same) > 1 else ""))
        node = node.parent
    return " > ".join(reversed(parts))


def _hidden_by_css(soup):
    css = " ".join(s.get_text() for s in soup.find_all("style"))
    css = re.sub(r"/\*.*?\*/|@[\w-]+[^{}]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}", " ", css, flags=re.S)      # @media rules depend on the device
    for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        if _HIDING.search(body):
            yield from soup.select(selector.strip())


def _sanitize(soup, source_id):
    report = []

    def drop(node, kind, location, text):
        report.append(removed(source_id, location, kind, text.strip()))
        node.extract()

    styled = [id(e) for e in _hidden_by_css(soup)]
    hidden = [(e, "hidden_element") for e in soup.find_all(True) if id(e) in styled or e.has_attr("hidden") or e.name in ("template", "noscript")
              or str(e.get("aria-hidden", "")).lower() == "true" or _HIDING.search(e.get("style", ""))]
    hidden += [(e, "white_text") for e in soup.find_all(style=_WHITE) if "background" not in e["style"].lower()]
    scripts = soup.find_all(["script", "iframe", "object", "embed"])
    places = {id(e): _path(e) for e in scripts + [e for e, _ in hidden]}
    for comment in soup.find_all(string=lambda t: isinstance(t, Comment)):
        drop(comment, "html_comment", _path(comment.parent), str(comment))
    for script in scripts:
        drop(script, "script", places[id(script)], script.get("src", "") + script.get_text())
    for element, kind in hidden:
        if not any(id(p) in places for p in element.parents):                   # a hidden block is reported once
            drop(element, kind, places[id(element)], element.get_text())
    for style in soup.find_all("style"):
        style.decompose()
    return report


def _table(element):
    rows = [[clean(cell.get_text()) for cell in tr.find_all(["th", "td"])] for tr in element.find_all("tr")]
    width = len(rows[0])
    return Table(rows[0], [(r + [""] * width)[:width] for r in rows[1:] if any(r)])


def extract(html, source_id):
    soup = BeautifulSoup(html, "html.parser")
    doc = Document(source_id, "html", removed=_sanitize(soup, source_id))
    main = soup.select_one("main.content")
    if main is None:
        raise ValueError(f"{source_id}: no <main class=\"content\">")
    for br in main.find_all("br"):
        br.replace_with(" ")
    headings = {}

    def section():
        heading = " > ".join(headings[n] for n in (2, 3) if n in headings) or headings.get(1, "")
        if not doc.sections or doc.sections[-1].heading != heading:
            doc.sections.append(Section(heading, [], heading))
        return doc.sections[-1].blocks

    def walk(node):
        for child in node.children:
            if isinstance(child, NavigableString):
                if clean(str(child)):
                    section().append(clean(str(child)))
                continue
            classes, text = child.get("class", []), clean(child.get_text())
            if child.name in _FURNITURE or not text:
                continue
            if "pagemeta" in classes:
                doc.meta["modified"], doc.meta["version"] = (b.get_text() for b in child.find_all("b")[:2])
            elif "archived" in classes:
                doc.meta["archived"] = True
            elif re.fullmatch("h[1-6]", child.name):
                level = min(int(child.name[1]), 3)
                for n in [n for n in headings if n >= level]:
                    del headings[n]
                headings[level] = text
            elif child.name in ("ul", "ol"):
                section().append("\n".join(f"- {clean(li.get_text())}" for li in child.find_all("li")))
            elif child.name == "table":
                section().append(_table(child))
            elif any(isinstance(c, Tag) and c.name in ("p", "div", "section", "article", "ul", "ol", "table", "h2", "h3", "h4") for c in child.children):
                walk(child)
            else:
                section().append(text)

    walk(main)
    return doc
