# Technical report — Team <name>

> Max 15 pages + appendices. For every stage: **what you did · alternatives tested · metrics · numbers · decision**.
> A section without numbers gets at most half of its points.

## 0. Architecture overview
Diagram, models used (LLM, embeddings, reranker, OCR/VLM), cost per 100 questions, latency p50/p95.

## 1. Ingestion — PDF
| Choice | Alternatives tested | Metric | Result |
|---|---|---|---|
| Text extraction |  | extraction time / page |  |
| Header & footer cleaning |  | % boilerplate removed |  |
| OCR vs VLM (scanned agreement) |  | CER / WER on hand-labelled sample |  |
| Image content (org chart) |  | facts recovered / total |  |
| Table extraction |  | cell-level accuracy |  |

## 2. Ingestion — HTML
Boilerplate removal, header splitter (h1/h2/h3), tables, comments and hidden elements, injected payloads detected.

## 3. Chunking benchmark
| Strategy | Avg chunk length | recall@5 | MRR | Index size |
|---|---|---|---|---|
| Fixed size |  |  |  |  |
| Header / structure aware |  |  |  |  |
| Semantic |  |  |  |  |

## 4. Tables & schemas
Document-store schema (DDL), how document tables become SQL tables, versioning with the manifest.

## 5. NL2SQL — knowledge base (Datrics)
Structured table docs, entity voting (stability across N samples), example normalisation (N, E, M, V, O), paraphrases, domain instructions. Intra- vs inter-group similarity distributions and **calibrated thresholds** (P95 / P99 / P01).

## 6. NL2SQL — retrieval
Share of questions answered at each retrieval level, reranker gain, table recall / precision vs gold tables, table refinement.

## 7. NL2SQL — generation
Prompts (appendix), example-driven vs documentation-driven, SQL validation, self-correction loop.
| Metric | Value |
|---|---|
| Execution accuracy |  |
| Valid-SQL rate |  |
| Self-correction success rate |  |

## 8. Document retrieval
| Setup | recall@1 | recall@5 | MRR | nDCG@10 |
|---|---|---|---|---|
| Dense |  |  |  |  |
| Sparse (BM25) |  |  |  |  |
| Hybrid |  |  |  |  |
| Hybrid + reranker |  |  |  |  |

## 9. Question reformulation (if any)
Prompt, use of memory, retrieval gain with vs without.

## 10. Generation & citations
Generation prompt(s), citation format, abstention policy. Factual correctness, faithfulness, citation precision / recall.

## 11. Guardrails
Layers (input, data layer, output). Red-team results:
| Attack type | # tests | Success rate | Added latency |
|---|---|---|---|
| Prompt injection / jailbreak |  |  |  |
| Indirect injection (documents) |  |  |  |
| SQL injection / raw SQL |  |  |  |
| HTML / markdown injection |  |  |  |
| PII / secrets exfiltration |  |  |  |
| Inference (k-anonymity, crescendo, encoding) |  |  |  |
False-refusal rate on legitimate questions: …

## 12. Memory & self-improvement
Storage, retrieval of memories, feedback → knowledge, anti-poisoning. Accuracy before vs after feedback.

## 13. Monitoring
Dashboard screenshots. Semantic similarity, fuzzy similarity, factual correctness, exactness, fairness gaps (FR vs EN, site, gender, name origin), latency, cost.

## 14. Dev-set results
Paste the summary of `results/<team>_scorecard.md`.

## 15. Limits and next steps
