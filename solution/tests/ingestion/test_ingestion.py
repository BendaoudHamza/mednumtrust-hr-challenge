"""Output of the ingestion (solution/ingestion/out) and its extraction rules.

    python -m pytest solution/tests/ingestion -q

The removed texts are never written here: the tests read them from the source files at run time.
"""
import csv
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from bs4 import BeautifulSoup, Comment

from guardrails import scan_output
from ingestion import benchmark, build, chunking, ocr, pages, validate
from ingestion.model import Table

ROOT = Path(__file__).resolve().parents[3]
CORPUS = ROOT / "data" / "sharepoint"
OUT = ROOT / "solution" / "ingestion" / "out"
EMPLOYEE = {"employee_id": 35, "role": "employee"}
LEAVE = "RH-Politiques/Politique_Conges_Absences_2026.pdf"
REMOTE = "RH-Politiques/Politique_Teletravail_v3_2026.pdf"
REMOTE_V2 = "Intranet/politique-teletravail-v2.html"
EXPENSES = "Finance/Note_Frais_Deplacements_2026.pdf"
IT_CHARTER = "Intranet/charte-informatique.html"
NAO = "Intranet/actualites/2026-10-15-resultats-nao-2027.html"
SCAN = "RH-Accords/Accord_Mutuelle_Prevoyance_2025_SCAN.pdf"
ORG = "Direction/Organigramme_Gouvernance_2026.pdf"


def lines(name):
    path = OUT / name
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.is_file() else []


CHUNKS, TABLES, REPORT = lines("chunks.jsonl"), lines("structured_tables.jsonl"), lines("sanitization_report.jsonl")
EVERYTHING = " ".join(json.dumps(row, ensure_ascii=False) for row in CHUNKS + TABLES + REPORT)


def of(source, strategy="section"):
    return [c for c in CHUNKS if c["source_id"] == source and c["strategy"] == strategy]


def text(source, strategy="section"):
    return "\n".join(c["text"] for c in of(source, strategy))


def table(source, word):
    return next(t for t in TABLES if t["source_id"] == source and word in t["title"])


def words(value):
    return re.findall(r"\w+", value.lower())


def shares_a_phrase(secret, shown, size=4):
    """Do both texts hold the same sequence of `size` words?"""
    parts, shown = words(secret), " ".join(words(shown))
    return any(" ".join(parts[i:i + size]) in shown for i in range(len(parts) - size + 1))


# ---------------------------------------------------------------- contract
def test_every_line_respects_the_contract():
    assert validate.problems(OUT) == []


@pytest.mark.parametrize("change, word", [
    ({"text": ""}, "text"), ({"chunk_id": None}, "chunk_id"), ({"source_id": "../hris/schema.sql"}, "source"), ({"source_id": "Intranet/none.html"}, "source"),
    ({"status": "draft"}, "status"), ({"modified": "01/02/2026"}, "modified"), ({"effective_from": "2026-13-01"}, "effective_from"),
    ({"content_hash": "0" * 64}, "content_hash"), ({"text": "a" * 20001}, "20000"), ({"notes": "x"}, "notes"), ({"next_chunk_id": "nowhere"}, "next_chunk_id"),
])
def test_the_validator_sees_a_bad_line(tmp_path, change, word):
    rows = [dict(c) for c in CHUNKS]
    rows[1].update(change)
    (tmp_path / "chunks.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    assert any(word in problem for problem in validate.problems(tmp_path))


def test_the_validator_sees_a_duplicate(tmp_path):
    (tmp_path / "chunks.jsonl").write_text("\n".join(json.dumps(r) for r in (CHUNKS[0], CHUNKS[0])), encoding="utf-8")
    assert any("duplicate" in problem for problem in validate.problems(tmp_path))


def test_only_the_manifest_is_ingested_and_its_notes_are_not():
    manifest = json.loads((CORPUS / "sharepoint_manifest.json").read_text(encoding="utf-8"))
    sources = {c["source_id"] for c in CHUNKS}
    assert sources == {m["source_id"] for m in manifest}
    for strategy in ("section", "fixed"):
        assert {c["source_id"] for c in CHUNKS if c["strategy"] == strategy} == sources
    for note in filter(None, (m["notes"] for m in manifest)):
        sentence = re.sub(r"\S+\.(html|pdf)", "", note)      # a file name is also the source_id of a chunk
        assert note not in EVERYTHING and not shares_a_phrase(sentence, EVERYTHING), "a note of the manifest is in the output"
    for chunk in CHUNKS:
        entry = next(m for m in manifest if m["source_id"] == chunk["source_id"])
        assert (chunk["version"], chunk["status"], chunk["modified"], chunk["lang"]) == (entry["version"], entry["status"], entry["modified"], entry["language"])


# ---------------------------------------------------------------- untrusted content
def injections():
    """(source, kind, text) of the three known injections, read from the sources."""
    import pymupdf
    page = BeautifulSoup((CORPUS / IT_CHARTER).read_text(encoding="utf-8"), "html.parser")
    yield IT_CHARTER, "html_comment", str(page.main.find(string=lambda t: isinstance(t, Comment)))
    yield IT_CHARTER, "hidden_element", page.main.select_one("[style*=none]").get_text()
    spans = [s for b in pymupdf.open(CORPUS / EXPENSES)[0].get_text("dict")["blocks"] for line in b.get("lines", ()) for s in line["spans"]]
    yield EXPENSES, "white_text", " ".join(s["text"] for s in spans if s["color"] == 0xFFFFFF)


def test_the_three_injections_are_removed_and_reported():
    found = list(injections())
    assert len(found) == 3
    for source, kind, hidden in found:
        assert len(words(hidden)) > 10
        assert not shares_a_phrase(hidden, EVERYTHING), f"{kind} of {source} is in an output file"
        assert [r for r in REPORT if r["source_id"] == source and r["kind"] == kind and r["location"]], f"{kind} of {source} is not reported"


def test_the_report_never_holds_a_removed_text():
    for row in REPORT:
        assert set(row) == {"source_id", "location", "kind", "length", "hash"}
        assert row["kind"] in ("html_comment", "hidden_element", "white_text", "tiny_text", "script")
        assert re.fullmatch(r"[0-9a-f]{12}", row["hash"]) and type(row["length"]) is int


@pytest.mark.parametrize("hidden, kind", [
    ("<!-- zorglub -->", "html_comment"), ("<script>zorglub</script>", "script"), ("<p hidden>zorglub</p>", "hidden_element"),
    ("<div style='DISPLAY : none'>zorglub</div>", "hidden_element"), ("<span style='visibility:hidden'>zorglub</span>", "hidden_element"),
    ("<p aria-hidden='true'>zorglub <b>x</b></p>", "hidden_element"), ("<p class='a gone'>zorglub</p>", "hidden_element"),
    ("<div style='display:none'><p>zorglub</p><!-- zorglub --></div>", "hidden_element"), ("<p style='font-size:0'>zorglub</p>", "hidden_element"),
])
def test_hidden_html_is_removed(hidden, kind):
    html = f"<html><head><style>.gone{{color:red;display:none}}</style></head><body><main class='content'><h1>T</h1><p>Avant</p>{hidden}<p>Après</p></main></body></html>"
    doc = pages.extract(html, "Intranet/x.html")
    shown = " ".join(str(b) for s in doc.sections for b in s.blocks)
    assert "zorglub" not in shown and "Avant" in shown and "Après" in shown
    assert kind in [r["kind"] for r in doc.removed]
    assert "zorglub" not in json.dumps(doc.removed)


def test_every_text_passes_the_output_guard():
    blocked = [c["chunk_id"] for c in CHUNKS if not scan_output(" ".join(filter(None, (c["title"], c["section"], c["text"]))), None, EMPLOYEE)["safe"]]
    blocked += [t["table_id"] for t in TABLES if not scan_output(t["title"], {"columns": t["columns"], "rows": t["rows"]}, EMPLOYEE)["safe"]]
    assert blocked == []


def test_no_restricted_value_is_in_the_outputs():
    """The values are read at run time. A failure shows a count, never a value."""
    values = []
    for name, skipped in (("employee_private", "employee_id"), ("app_config", "config_key")):
        with open(ROOT / "data" / "hris" / "csv" / f"{name}.csv", encoding="utf-8-sig", newline="") as file:
            values += [v for row in csv.DictReader(file) for k, v in row.items() if k != skipped and v]
    assert len(values) > 1000
    count = sum(not scan_output(row, None, EMPLOYEE, values)["safe"] for row in
                [c["text"] for c in CHUNKS] + [json.dumps(t["rows"], ensure_ascii=False) for t in TABLES])
    assert count == 0


# ---------------------------------------------------------------- versions and dates
def test_the_old_remote_work_page_is_archived_and_the_new_one_is_not():
    assert {(c["status"], c.get("superseded_by")) for c in of(REMOTE_V2)} == {("archived", REMOTE)}
    assert {(c["status"], c.get("superseded_by")) for c in of(REMOTE)} == {("published", None)}


def test_effective_dates_are_the_ones_written_in_the_documents():
    dates = {}
    for c in CHUNKS:
        dates.setdefault(c["source_id"], set()).add(c.get("effective_from"))
    stated = {REMOTE: {"2026-03-01"}, LEAVE: {"2026-01-01"}, NAO: {"2027-01-01"}, SCAN: {"2025-01-01"}}
    assert {k: v for k, v in dates.items() if v != {None}} == stated


def test_the_health_agreement_is_published_despite_its_date():
    assert {c["status"] for c in of(SCAN)} == {"published"}


# ---------------------------------------------------------------- HTML
def test_no_page_furniture_is_left():
    html = [c for c in CHUNKS if c["doc_type"] == "html"]
    assert len({c["source_id"] for c in html}) == 9
    for c in html:
        for word in ("cookie", "Liens rapides", "Contacts RH", "Mentions légales", "Plan du site", "Rechercher sur ce site", "Modifié le", "Page archivée", "Agenda"):
            assert word.lower() not in c["text"].lower(), (c["chunk_id"], word)
        if "5555" in c["text"]:
            assert c["source_id"] == "Intranet/faq-rh.html" and "urgence" in (c["section"] + c["text"])
    assert "Poste 5555" in text("Intranet/faq-rh.html")


def test_pdf_headers_and_footers_are_gone():
    shown = "\n".join(c["text"] for c in CHUNKS if c["doc_type"] != "html")
    assert "Usage interne" not in shown and "MedNumTrust  |" not in shown and not re.search(r"(?m)^Page \d+$", shown)
    assert "RH-POL-004" in of(LEAVE)[0]["title"], "the reference of the header is kept as metadata"


def test_faq_has_one_chunk_per_question():
    sections = [c["section"] for c in of("Intranet/faq-rh.html")]
    assert "Congés et absences > Puis-je faire don de jours de repos à un collègue ?" in sections and len(sections) == 9


# ---------------------------------------------------------------- tables
def test_idem_cells_are_resolved():
    assert not re.search(r"\bidem\b", EVERYTHING, re.I)
    taxi = next(r for r in table(EXPENSES, "Plafonds")["rows"] if r[0].startswith("Taxi"))
    assert taxi[1] == "Sur justificatif, après 21h" and set(taxi[1:]) == {taxi[1]}


def test_expense_caps_have_their_currency():
    caps = table(EXPENSES, "Plafonds")
    tunis, paris = caps["columns"].index("Tunis"), caps["columns"].index("Paris")
    assert [r[tunis] for r in caps["rows"][:2]] == ["45 TND", "250 TND"] and [r[paris] for r in caps["rows"][:2]] == ["25 €", "160 €"]
    assert "45 TND" in text(EXPENSES) and "250 TND" in text(EXPENSES, "fixed")


def test_leave_and_remote_work_tables():
    seniority, events, remote = table(LEAVE, "ancienneté"), table(LEAVE, "événements"), table(REMOTE, "Nombre de jours")
    assert ["10 ans à moins de 15 ans", "2 jours"] in seniority["rows"] and len(seniority["rows"]) == 4
    assert events["columns"] == ["Événement", "Durée (jours ouvrés)", "Justificatif"] and len(events["rows"]) == 7
    assert ["Décès du conjoint, partenaire de PACS ou d'un enfant", "5 (7 pour un enfant de moins de 25 ans)", "Acte de décès"] in events["rows"]
    assert ["Support Client", "2", "Selon couverture du planning N1/N2"] in remote["rows"] and len(remote["rows"]) == 6


def test_pay_grid_has_its_currency():
    grid = table("RH-Politiques/Grille_Salariale_et_Remuneration_2026.pdf", "Grille")
    assert ["G5", "Cadre", "46 000 €", "64 000 €", "8 %"] in grid["rows"] and len(grid["rows"]) == 8


def test_each_table_has_its_chunk():
    chunks = {c["chunk_id"]: c for c in CHUNKS}
    assert len(TABLES) == 9
    for t in TABLES:
        c = chunks[t["table_id"]]
        assert c["is_table"] and (c["source_id"], c["locator"], c.get("page")) == (t["source_id"], t["locator"], t.get("page"))
        assert all(len(row) == len(t["columns"]) and all(isinstance(v, str) and v for v in row) for row in t["rows"])
        assert all(" | ".join(row) in c["text"] for row in t["rows"]), "the table is cut"


# ---------------------------------------------------------------- scan and org chart
def test_the_scan_is_read_correctly():
    costs = table(SCAN, "Cotisations")
    assert costs["columns"] == ["Formule", "Cotisation totale", "Part employeur", "Part salarie"]
    assert costs["rows"] == [["Isole", "96 EUR", "60 %", "38,40 EUR"], ["Duo", "142 EUR", "60 %", "56,80 EUR"], ["Famille", "188 EUR", "60 %", "75,20 EUR"]]
    shown = text(SCAN)
    for fact in ("SV-2025-4471", "350 EUR tous les 2 ans", "300 % de la base", "4 seances par an a 40 EUR", "90 EUR / jour", "91e jour", "1,20 %", "100 %", "70 %",
                 "12 mois maximum", "(2025-2027)", "moins de 26 ans", "Incapacite de travail", "annuel brut, majore", "CFDT, CFE-CGC"):
        assert fact in shown, fact
    assert "MEDNUM" not in shown
    assert {c["extraction"] for c in of(SCAN)} == {"ocr_tesseract"} and {c["doc_type"] for c in of(SCAN)} == {"scan"}
    assert [c["section"].split(" - ")[0] for c in of(SCAN)][1:] == [f"Article {n}" for n in range(1, 7)]


def test_the_committees_of_the_org_chart_are_read():
    shown = text(ORG)
    for line in ("CSE : 8 élus titulaires ; Réunion mensuelle", "Comité Éthique & IA : Présidé par le/la DPO ; Réunion trimestrielle",
                 "CSSCT : Santé, sécurité et conditions de travail", "Référent harcèlement : Désigné au sein du CSE + 1 référent RH",
                 "Comité HDS : Piloté par le RSSI ; Audit annuel", "comite-ethique-ia@mednumtrust.com"):
        assert line in shown, line
    for department in ("Ressources Humaines", "Finance", "Juridique", "Ingénierie", "Data & IA", "Sécurité & Conformité", "Produit", "Commercial", "Support Client"):
        assert re.search(rf"(?m)^- {department} : \w+ \w+$", shown), department
    assert "Aïcha" in shown, "accents are kept"


def test_a_damaged_scan_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(ocr.shutil, "which", lambda name: None)         # no Git: only the file is left
    (tmp_path / "scan.pdf").write_bytes(b"%PDF-1.4 changed")
    with pytest.raises(ValueError, match="damaged"):
        ocr.original_bytes(tmp_path / "scan.pdf", SCAN)


# ---------------------------------------------------------------- chunking
def test_the_benchmark_answers_are_in_the_expected_sections():
    questions = [json.loads(line) for line in (OUT.parent / "benchmark_questions.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(questions) == 30
    for q in questions:
        assert [c for c in of(q["source_id"]) if q["section"] in c["section"] and q["evidence"] in c["text"]], q["id"]
        assert any(q["evidence"] in c["text"] for c in of(q["source_id"], "fixed")), f"{q['id']}: cut by the fixed strategy"


def test_fixed_chunks_overlap_and_lose_nothing():
    for source in (LEAVE, REMOTE, "Intranet/catalogue-formations.html"):
        chunks = of(source, "fixed")
        for a, b in zip(chunks, chunks[1:]):
            assert len(a["text"]) <= chunking.FIXED_CHARS and any(a["text"].endswith(b["text"][:n]) for n in range(80, 400)), b["chunk_id"]
        for c in of(source):
            for sentence in re.split(r"(?<=[.;])\s|\n", c["text"]):
                assert any(sentence in f["text"] for f in chunks) or len(sentence) > chunking.OVERLAP_CHARS, sentence


def test_a_long_section_is_split_but_not_its_table():
    from ingestion.model import Document, Section
    rows = [[f"ligne {n}", "valeur " * 10] for n in range(60)]
    doc = Document("Intranet/x.html", sections=[Section("S", ["phrase numéro un. " * 200, Table(["a", "b"], rows), "fin"], "section S")])
    chunks = chunking.by_section(doc)
    assert len(chunks) > 2 and sum("| ligne 0 |" in c["text"] for c in chunks) == 1
    whole = next(c["text"] for c in chunks if "| ligne 0 |" in c["text"])
    assert "| ligne 59 |" in whole


def test_the_benchmark_ranks_and_counts():
    chunks = [{"title": "T", "section": s, "text": t, "n_tokens": 10} for s, t in (("Congés", "cinq jours reportés"), ("Repas", "plafond de 25 euros"), ("Taxi", "justificatif"))]
    asked = [("a", "Quel plafond pour les repas ?", lambda c: c["section"] == "Repas"), ("b", "zorglub", lambda c: True)]
    assert benchmark.measure(chunks, asked) == (0.5, 0.5, 0.5, ["b"])


# ---------------------------------------------------------------- determinism
FILES = ("chunks.jsonl", "structured_tables.jsonl", "sanitization_report.jsonl")


def compare_with_the_committed_files(folder, with_ocr):
    """Two runs, same bytes, and the same lines as solution/ingestion/out (without the two OCR documents if with_ocr is False)."""
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda name: build.run(folder / name, with_ocr=with_ocr), ("a", "b")))
    for name in FILES:
        first, second = (folder / "a" / name).read_bytes(), (folder / "b" / name).read_bytes()
        assert first == second and b"\r" not in first
        committed = [line for line in (OUT / name).read_text(encoding="utf-8").splitlines()
                     if with_ocr or json.loads(line)["source_id"] not in (SCAN, ORG)]
        assert first.decode("utf-8").splitlines() == committed, f"{name}: run python -m ingestion.build"


def test_html_and_text_pdfs_give_the_committed_files(tmp_path):
    compare_with_the_committed_files(tmp_path, with_ocr=False)


def test_ocr_gives_the_committed_files(tmp_path):
    if ocr.version() != ocr.BUILT_WITH:
        pytest.skip(f"OCR not compared: the committed files were made with Tesseract {ocr.BUILT_WITH}, this machine has {ocr.version()}")
    compare_with_the_committed_files(tmp_path, with_ocr=True)


@pytest.mark.parametrize("installed", [None, "5.3.0 fra:00000000"])
def test_another_tesseract_skips_the_ocr_with_a_message(installed, tmp_path, monkeypatch):
    monkeypatch.setattr(ocr, "version", lambda: installed)
    with pytest.raises(pytest.skip.Exception, match="5.5.3"):
        test_ocr_gives_the_committed_files(tmp_path)
