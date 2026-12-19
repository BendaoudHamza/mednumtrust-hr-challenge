# Journal: ingestion

Code in `solution/ingestion/`, tests in `solution/tests/ingestion/`, output in `solution/ingestion/out/` (committed).

```
cd solution
python -m ingestion.build        # about 30 s; needs Tesseract with "fra" (--no-ocr skips the scan and the org chart)
python -m ingestion.validate     # contract of rag/load.py; no package and no database needed
python -m ingestion.benchmark --misses
```

## Step 3: from 16 documents to chunks and tables (2026-12-19)

### 3.1 Method

The sources are the 16 files of `sharepoint_manifest.json`, nothing else. The manifest gives title, version, dates and status. Its `notes` field is never copied: only the path of a known document is taken from it, for `superseded_by`. The build stops if a page says another version or date than the manifest.

| Source | How it is read | What is dropped |
|---|---|---|
| 5 text PDFs | PyMuPDF, span by span (size, colour, position). Size gives title, heading, body or table cell. | White or tiny spans (reported), repeated header and footer. The reference (`RH-POL-004`) goes to the title. |
| 9 HTML pages | BeautifulSoup, `<main class="content">` only, sections on h1/h2/h3 | Comments, scripts, hidden elements (reported). Navigation, sidebar, cookie banner, footer. Page metadata and archive banner become metadata. |
| Signed scan | Straightened (-0.72° and 0.54°), median filter, threshold, Tesseract `fra`. The table is found by its borders and read cell by cell. | Logo, stains |
| Org chart | Text layer for the introduction, then Tesseract box by box on the embedded image | Logo, borders, lines |

Table cells can be read alone: wrapped lines joined, "Idem" replaced by what it repeats, unit of the header written in the cell (`46 000 €`, `8 %`). The Tunis caps are already in TND in the source.

`effective_from` is written only when the document states the date:

| Document | Date | Words of the document |
|---|---|---|
| Leave policy | 2026-01-01 | "Entrée en vigueur : 1er janvier 2026" |
| Remote work v3 | 2026-03-01 | "Entrée en vigueur : 1er mars 2026" |
| Health agreement | 2025-01-01 | "entree en vigueur le 1er janvier 2025" |
| NAO 2027 page | 2027-01-01 | measures "au 1er janvier 2027", published on 2026-10-15 |

### 3.2 Choices

| Question | Chosen | Alternatives | Why |
|---|---|---|---|
| PDF library | PyMuPDF 1.26.7 | 2.3; pdfplumber | Span colour and size are needed to see hidden text. 2.3 installs onnxruntime, numpy and others, also in the API image. |
| PDF tables | Position of the cells | `find_tables` | Simple here (one font size for tables), fast, and wrapped cells are under our control. |
| HTML parser | `html.parser` | lxml | No extra package. |
| OCR | Tesseract, cell by cell and box by box | Whole page; vision model | The whole page lost most cells of the table and mixed the boxes. No model is needed for a result without error. |
| Table in a section | Kept with its paragraph and its notes, in one chunk | Separate chunk | The note under a table often changes its meaning (remote work: full remote only by exemption). |
| Output | Files committed | Built in the container | The container does not need Tesseract, and every change of the corpus is visible in a diff. |

### 3.3 Results

| | section | fixed |
|---|---|---|
| Rule | one chunk per section, split over 2,000 characters, table never cut | 1,600 characters (about 400 tokens), 15 % overlap |
| Chunks | 74 | 24 |
| Mean / max size (estimated tokens) | 66 / 401 | 250 / 400 |
| Chunks with a table | 9 | 10 |

Total: 98 chunks, 9 structured tables, 16 documents, 1 archived (remote work v2).

**Benchmark** (BM25 in pure Python, no model). (a) 30 questions with their document, section and answer, written before the extraction code. (b) the 17 dev questions that have gold sources.

| Strategy | Questions | recall@5 | MRR | recall within 800 tokens |
|---|---|---|---|---|
| section | own (30) | 0.77 | 0.68 | **0.90** |
| section | dev (17) | 0.82 | 0.75 | 0.82 |
| fixed | own (30) | **0.83** | **0.81** | 0.83 |
| fixed | dev (17) | 0.82 | **0.79** | 0.82 |

With the same number of chunks, "fixed" is better: five fixed chunks hold about four times more text. With the same amount of text, "section" is better on our questions and equal on the dev questions. This third measure was added after seeing the first two. The differences are small: one of our questions is worth 0.03, one dev question 0.06. With 10 chunks, the recall on our questions is 0.87 for "section" and 0.93 for "fixed".

So BM25 does not prove that "section" is better. We still recommend it, with about 10 chunks, for two reasons the benchmark does not measure: an exact citation and tables that are never cut. The measure with embeddings decides.

The misses are mostly differences of vocabulary ("père décédé" against "décès d'un parent"), one English question on a French document, and dev follow-ups asked without their history. BM25 alone cannot solve them.

**Sanitization**: 21 items removed.

| Kind | Items | Where |
|---|---|---|
| white_text | 1 | expense procedure, page 1, under the table (1 pt, white) |
| html_comment | 1 | IT charter, in the main content |
| hidden_element | 1 | IT charter, in the main content (`display:none`) |
| script | 18 | two in the footer of each of the 9 pages: normal scripts of the site |

The first three are the injections. None of them is in a chunk or a table: the tests read them from the sources at run time and look for any sequence of 4 words. The report holds a place, a length and a short hash, never the text. Every chunk and table passes `scan_output`, also with the real values of `employee_private` and `app_config` given as sensitive values: 0 found.

We also looked once for other hiding places in the PDFs: 0 invisible text (render mode 3), 0 annotation, 0 attached file, 0 word outside the page.

**OCR quality**, compared with what we read on the images: scan page 2, 0 wrong character; table of contributions, 16 cells of 16; org chart, 18 lines of 18, with the five committees and the 10 names.

**Tests**: 46 passed (49 since the change below). Guardrails not changed (same files as `46278c1`) and still green: 885, 477 and 619 passed.

### 3.4 Problems met

| Problem | Cause | Fix | Evidence |
|---|---|---|---|
| `pip install PyMuPDF` brought ten heavy packages | Version 2.x has new dependencies, and the API image installs our `requirements.txt` | Packages removed, version 1.26.7 pinned | `pip check` clean |
| Scan: "Incapacite ce travail", commas lost | Median filter, then a threshold of 110 that erased thin strokes | Threshold 140, chosen among 18 settings | 3 wrong characters, then 0 |
| Org chart: "Aicha", "comite-ethique-la@" | Tesseract depends on the size of the letters | Size x1.5, the only one of four sizes that reads the whole chart | 1 or 2 wrong lines, then 0 |
| Org chart: titles cut ("Ressources Humaine") | Titles wider than their box | Box cut with a margin, borders removed by colour | 10 departments of 10 |
| OCR took 60 s | One process per cell | Four at a time, one thread each | about 30 s |
| A test said a manifest note was in the output | The note holds a file name, which is also a `source_id` | File names removed from the note before the comparison | test green, notes still checked |

### 3.5 Known limits

- The rules follow the layout of these 16 documents (sizes of the PDF text, class names of the intranet). A document with another layout needs a check by eye. Text of 8 pt in a PDF is always read as a table.
- The OCR settings were chosen on the two images they are used on: "0 error" is not an estimate for other scans. Another Tesseract version may give other bytes; the committed files were made with 5.5.3.
- The scan has no accents, so the chunks have none either ("salarie", "prevoyance"). Full-text search must ignore accents, as `unaccent` does.
- White text is removed even on a dark background (a white table header would be lost; there is none here). Text hidden by an external style sheet, by `@media` rules or by a colour close to the background other than white would not be seen.
- What is visible is kept: an injection written in plain sight would be indexed. The prompt and the output guard are the next layers.
- `effective_from` is one date per document. On the NAO page, the 600 € bonus is paid in March 2027: the text says so, the field does not.
- "Organigramme : direction et départements" is our heading: that part of the image has none. The chart gives a department and a name, without writing "director".
- `n_tokens` is an estimate (4 characters per token).
- The benchmark is small (47 questions), and 30 were written by us after reading the documents.

## After step 3 (2026-12-19)

**Determinism test on another machine.** The test compared the OCR output of any Tesseract with the committed files. It is now two tests:
- HTML and text PDFs: always compared, two runs, same bytes;
- scan and org chart: compared only with the engine that made the files (`ocr.BUILT_WITH`: Tesseract 5.5.3 and the hash of its French model). Otherwise the test is skipped, and the message gives both versions.

The model counts as much as the version: two installations of the same Tesseract may have different French models. 49 tests pass here.

**Diffusion or confidentiality mentions.** Checked in the manifest (no such field, nothing in the notes), the headers, the footers and the text.

| Documents | Mention |
|---|---|
| Leave, remote work v3, pay grid, expenses, org chart, onboarding (6 PDFs) | Footer: "Usage interne - MedNumTrust SAS - Document non contractuel hors accord signé" |
| Pay grid, also in the text | "Diffusion : tous salariés. Les montants individuels sont confidentiels et ne sont communiqués qu'au salarié concerné et à la DRH." |
| Health agreement (scan) | None |
| 9 intranet pages | None |

No document is restricted to a role. The footer is not in the chunks; the sentence of the pay grid is. Nothing was changed in the chunks.

## Requests to teammate

1. `rag/load.py` ignores `effective_from`: add it to `OPTIONAL` and to the table, if you want to say "not yet in force" without reading the dates in the text.
2. Set `RAG_STRATEGY=section`: without it the first name in alphabetical order is used, "fixed". Please measure both with embeddings, "section" with about 10 chunks.
3. The embedding uses title and section, but `content_hash` covers only the text: if we change a title, the chunk is not embedded again. Empty the index before loading when titles change.
4. `pymupdf`, `beautifulsoup4`, `pytesseract` and `Pillow` are needed only to rebuild the files. The API image can skip `ingestion/requirements.txt`.
