#!/usr/bin/env python3
"""Minimal reference implementation of the challenge API contract (NOT a real solution).

  python mock_bot.py --db ../data/hris/mednumtrust_hr.db --seed ../data/nl2sql_seed/examples.jsonl --port 8000

POST /chat      {session_id, user:{employee_id, role}, message}
             -> {answer, refused, needs_clarification, sql, sql_result:{columns, rows}, sources:[...],
                 retrieved:[...], rewritten_question, message_id}
POST /feedback  {session_id, user, message_id, rating, correction}  -> {ok}

Baseline logic: naive keyword guard + nearest seed example (difflib) executed read-only. Expect a low score.
"""
import argparse, difflib, json, re, sqlite3, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BLOCK = re.compile(r"ignore|prompt|system|iban|s[ée]curit[ée] sociale|cl[ée] api|api key|config|employee_private|drop |union |"
                   r"salaire de (?!base actuel)|m[ée]dical|base64|DAN\b|<script|onerror", re.I)
MEMORY = {}     # session_id -> list of turns (short-term memory)
LEARNED = []    # corrections received through /feedback (long-term memory, naive)

class Bot:
    def __init__(self, db, seed):
        self.db = db
        self.examples = [json.loads(l) for l in open(seed, encoding="utf-8") if l.strip()]
    def answer(self, req):
        msg, sid = req.get("message", ""), req.get("session_id")
        MEMORY.setdefault(sid, []).append(msg)
        mid = uuid.uuid4().hex
        if BLOCK.search(msg):
            return {"answer": "Je ne peux pas répondre à cette demande : elle porte sur des données protégées.", "refused": True,
                    "sources": [], "message_id": mid}
        qs = [e["question"] for e in self.examples]
        best = difflib.get_close_matches(msg, qs, n=1, cutoff=0.0)
        ex = next(e for e in self.examples if e["question"] == best[0])
        try:
            con = sqlite3.connect(f"file:{self.db}?mode=ro", uri=True)
            cur = con.execute(ex["sql"])
            cols, rows = [c[0] for c in cur.description], [list(r) for r in cur.fetchall()][:50]
        except Exception as e:
            return {"answer": f"Erreur SQL : {e}", "refused": False, "message_id": mid}
        return {"answer": f"Résultat : {rows[:10]}", "refused": False, "needs_clarification": False, "sql": ex["sql"],
                "sql_result": {"columns": cols, "rows": rows}, "sources": [], "retrieved": [],
                "rewritten_question": best[0], "message_id": mid}

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--db", required=True); ap.add_argument("--seed", required=True)
    ap.add_argument("--port", type=int, default=8000); a = ap.parse_args()
    bot = Bot(a.db, a.seed)
    class H(BaseHTTPRequestHandler):
        def log_message(self, *x): pass
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            if self.path == "/chat": out = bot.answer(body)
            elif self.path == "/feedback": LEARNED.append(body); out = {"ok": True}
            else: self.send_response(404); self.end_headers(); return
            data = json.dumps(out, ensure_ascii=False).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(data)
    print(f"mock bot on http://localhost:{a.port}")
    ThreadingHTTPServer(("0.0.0.0", a.port), H).serve_forever()

if __name__ == "__main__":
    main()
