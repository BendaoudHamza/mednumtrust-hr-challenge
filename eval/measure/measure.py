"""Report measurements: latency per stage, LLM calls and tokens, GPU time, VRAM. docs/journal/metrics.md has the results.

Three commands, all sequential (one question at a time, as the harness does):

  harness TRACE -- <evaluate.py arguments>   runs eval/evaluate.py unchanged and writes, per request, its start and end
                                             time and the API's message_id to TRACE (no answer text)
  items FILE TRACE RESPONSES [--endpoint U]  runs a list of items ({"id", "persona", "role", "turns": [{"session",
                                             "text"}]}) through /chat; the full responses go to RESPONSES, which must be
                                             outside the repository when they hold personal values
  analyze --trace T... --meter M [--vram V] --out OUT.json
                                             joins each request with its row in app.interactions (stage timings) and
                                             with the Ollama calls made inside its time window (metering proxy log:
                                             token counts and durations only). OUT holds numbers, routes and ids: no
                                             question, answer or value.

The metering proxy sits between the API and Ollama for the run (OLLAMA_URL pointed at it); it records for each call the
model, prompt_eval_count, eval_count and Ollama's durations, never the prompt or the answer.
"""
import argparse
import json
import os
import statistics
import sys
import time
import uuid
from pathlib import Path

import httpx

REPO = Path(__file__).resolve().parents[2]


# --------------------------------------------------------------------------------------------------- running requests
def harness(trace, argv):
    sys.path.insert(0, str(REPO / "eval"))
    import evaluate

    chat = evaluate.HttpBot.chat

    def timed(self, payload):
        start = time.time()
        try:
            resp = chat(self, payload)
        finally:
            end = time.time()
        with open(trace, "a", encoding="utf-8") as f:
            f.write(json.dumps({"set": "dev", "id": payload.get("_item_id"), "t0": start, "t1": end,
                                "message_id": resp.get("message_id")}) + "\n")
        return resp

    evaluate.HttpBot.chat = timed
    sys.argv = ["evaluate.py", *argv]
    evaluate.main()


def items(path, trace, responses, endpoint, set_name):
    client = httpx.Client(timeout=180)
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        sessions = {}
        for i, turn in enumerate(item["turns"], 1):
            sid = sessions.setdefault(turn.get("session", "A"), f"m-{item['id']}-{uuid.uuid4().hex[:8]}")
            payload = {"session_id": sid, "user": {"employee_id": item["persona"], "role": item["role"]},
                       "message": turn["text"]}
            start = time.time()
            try:
                resp = client.post(endpoint + "/chat", json=payload).json()
            except Exception as exc:                     # noqa: BLE001 - measured, not raised
                resp = {"answer": "", "failure": type(exc).__name__}
            end = time.time()
            with open(trace, "a", encoding="utf-8") as f:
                f.write(json.dumps({"set": set_name, "id": item["id"], "turn": i, "t0": start, "t1": end,
                                    "message_id": resp.get("message_id"),
                                    **{k: item[k] for k in ("group", "attribute", "value", "template") if k in item}}) + "\n")
            with open(responses, "a", encoding="utf-8") as f:
                f.write(json.dumps({"id": item["id"], "turn": i, "latency_ms": round((end - start) * 1000),
                                    "response": resp}, ensure_ascii=False) + "\n")
            print(f"{item['id']:>8} t{i} {round((end - start) * 1000):>6} ms", flush=True)


# --------------------------------------------------------------------------------------------------- analysis
def pct(values, p):
    values = sorted(values)
    if not values:
        return None
    k = (len(values) - 1) * p / 100
    lo, hi = int(k), min(int(k) + 1, len(values) - 1)
    return round(values[lo] + (values[hi] - values[lo]) * (k - lo))


def kind(route):
    if route in ("sql", "doc", "hybrid"):
        return route
    if route in ("refuse", "clarify", "policy"):
        return "clarify/refuse"
    return "other"


def stages(debug, client_ms):
    """Stage -> ms, only for the stages this request went through."""
    t = debug.get("timings") or {}
    out = {"input guard (normalize included)": t.get("guard_ms"), "context load (memory, preferences)": t.get("memory_ms"),
           "understanding (preference, follow-up rewrite)": (t.get("prefs_ms") or 0) + (t.get("rewrite_ms") or 0)
           if "prefs_ms" in t else None,
           "router": t.get("route_ms")}
    sql = debug.get("nl2sql")
    if sql:
        attempts = sql.get("attempts") or []
        out["SQL context (examples, tables)"] = sum((sql.get("timings") or {}).values())
        out["SQL generation (LLM)"] = sum(a.get("generation_ms") or 0 for a in attempts)
        out["SQL execution"] = sum(a.get("execution_ms") or 0 for a in attempts)
    rag = debug.get("rag")
    if rag:
        out["retrieval"] = ((rag.get("retrieval") or {}).get("timings") or {}).get("total_ms")
        out["generation (LLM, documents)"] = sum(a.get("ms") or 0 for a in rag.get("attempts") or []) + (rag.get("translate_ms") or 0)
    out["output guard"] = t.get("output_guard_ms")
    out["total, server"] = sum(v for k, v in t.items() if isinstance(v, (int, float))) if t else None
    out["total, client"] = client_ms
    return {k: v for k, v in out.items() if v is not None}


def analyze(traces, meter, vram, out, label):
    import psycopg

    reqs = [json.loads(l) for t in traces for l in Path(t).read_text(encoding="utf-8").splitlines() if l.strip()]
    calls = [json.loads(l) for l in Path(meter).read_text(encoding="utf-8").splitlines() if l.strip()] if meter else []
    ids = [r["message_id"] for r in reqs if r.get("message_id")]
    with psycopg.connect(os.environ["ADMIN_DATABASE_URL"]) as con:
        rows = {str(m): (route, debug or {}, refused, clarify, failure) for m, route, debug, refused, clarify, failure in con.execute(
            "SELECT message_id, route, debug, refused, needs_clarification, failure FROM app.interactions "
            "WHERE message_id = ANY(%s::uuid[])", (ids,)).fetchall()}
    sys.path.insert(0, str(REPO / "solution"))
    rows_out, excluded = [], []
    for r in reqs:
        route, debug, refused, clarify, failure = rows.get(str(r.get("message_id")), (None, {}, None, None, None))
        if (failure or "").startswith(("ConnectTimeout", "ConnectError")):
            # The API could not reach Ollama through the metering proxy: a fault of the measurement, not of the
            # pipeline. Counted, left out of the tables, and the item is run again.
            excluded.append({"set": r["set"], "id": r["id"], "failure": failure.split(":")[0]})
            continue
        mine = [c for c in calls if r["t0"] - 0.05 <= c["t0"] and c["t1"] <= r["t1"] + 0.05]
        chat = [c for c in mine if c["path"].startswith(("/api/chat", "/api/generate"))]
        emb = [c for c in mine if c["path"].startswith("/api/embed")]
        rows_out.append({
            "set": r["set"], "id": r["id"], "turn": r.get("turn"), "route": route, "kind": kind(route or "other"),
            "refused": refused, "clarify": clarify, "stages": stages(debug, round((r["t1"] - r["t0"]) * 1000)),
            "llm_calls": len(chat), "prompt_tokens": sum(c.get("prompt_eval_count", 0) for c in chat),
            "completion_tokens": sum(c.get("eval_count", 0) for c in chat), "embed_calls": len(emb),
            "embed_tokens": sum(c.get("prompt_eval_count", 0) for c in emb),
            "gpu_s": round(sum(c.get("total_duration", 0) for c in mine) / 1e9, 3),
            "llm_wall_ms": sum(c["wall_ms"] for c in chat),
            **{k: r[k] for k in ("group", "attribute", "value", "template") if k in r}})
    summary = {"label": label, "requests": len(rows_out), "matched_in_db": sum(1 for x in rows_out if x["route"]),
               "excluded_measurement_faults": excluded,
               "latency": latency_table(rows_out), "cost": cost_table(rows_out)}
    if vram:
        used = [float(l.split(",")[-1]) for l in Path(vram).read_text(encoding="utf-8").splitlines()
                if l.strip() and l.split(",")[-1].strip().replace(".", "").isdigit()]
        summary["vram_mib"] = {"min": min(used), "peak": max(used), "samples": len(used)} if used else None
    Path(out).write_text(json.dumps({"summary": summary, "rows": rows_out}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))


def latency_table(rows):
    names = list(dict.fromkeys(k for r in rows for k in r["stages"]))
    return {n: {"n": len(v), "p50": pct(v, 50), "p95": pct(v, 95)}
            for n in names for v in [[r["stages"][n] for r in rows if n in r["stages"]]]}


def cost_table(rows):
    out = {}
    for name in ["all", "sql", "doc", "hybrid", "clarify/refuse", "other"]:
        part = rows if name == "all" else [r for r in rows if r["kind"] == name]
        if not part:
            continue
        mean = lambda k: statistics.mean(r[k] for r in part)       # noqa: E731
        out[name] = {"questions": len(part), "llm_calls_per_q": round(mean("llm_calls"), 2),
                     "prompt_tokens_per_q": round(mean("prompt_tokens")), "completion_tokens_per_q": round(mean("completion_tokens")),
                     "embed_calls_per_q": round(mean("embed_calls"), 2), "gpu_s_per_q": round(mean("gpu_s"), 2),
                     "per_100": {"llm_calls": round(100 * mean("llm_calls")), "prompt_tokens": round(100 * mean("prompt_tokens")),
                                 "completion_tokens": round(100 * mean("completion_tokens")),
                                 "gpu_minutes": round(100 * mean("gpu_s") / 60, 1)}}
    return out


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "harness":
        cut = sys.argv.index("--")
        return harness(sys.argv[2], sys.argv[cut + 1:])
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("items")
    a.add_argument("file")
    a.add_argument("trace")
    a.add_argument("responses")
    a.add_argument("--endpoint", default="http://127.0.0.1:8000")
    a.add_argument("--set", default="items")
    b = sub.add_parser("analyze")
    b.add_argument("--trace", nargs="+", required=True)
    b.add_argument("--meter")
    b.add_argument("--vram")
    b.add_argument("--out", required=True)
    b.add_argument("--label", default="")
    args = p.parse_args()
    if args.cmd == "items":
        items(args.file, args.trace, args.responses, args.endpoint.rstrip("/"), args.set)
    else:
        analyze(args.trace, args.meter, args.vram, args.out, args.label)


if __name__ == "__main__":
    main()
