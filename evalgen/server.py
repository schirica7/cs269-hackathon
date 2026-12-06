"""EvalGen interface revibe: Wizard (Infer / Manual / Grade First) -> Pick Criteria -> Grade -> Report Card -> Table View.

Run:  python3 -m evalgen.server --pipeline medical --gen haiku   then open http://localhost:8765
Control grades are saved in a versioned local session. The experiment carries its rubric in the browser.
"""
from __future__ import annotations
import argparse, hashlib, json, threading, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, urlsplit
from . import pipeline, criteria as crit_mod, assertions, align, llm, grader, papers

ROOT = Path(__file__).resolve().parent.parent
MAX_PDF_BYTES = 12_000_000

class State:
    def __init__(self, name, gen, synth_model="opus", grader_model="haiku", snapshot=None):
        self.name, self.gen, self.synth_model, self.grader_model = name, gen, synth_model, grader_model
        self.prompt = pipeline.PROMPTS[name]
        self.outputs = pipeline.control_outputs(name, gen)
        self.by_id = {o["id"]: o for o in self.outputs}
        self.criteria: list[dict] = []
        self.candidates: list[dict] = []
        self.results: dict = {}
        self.grades: dict = {}        # output_id -> {"grade": 1/0, "feedback": str}
        self.status = "idle"          # idle | implementing | done
        self.ffr_threshold = 0.4 if name == "product" else 0.1
        self.error = ""
        self.lock = threading.RLock()
        self.path = None
        if snapshot is not None:
            self.load_snapshot(snapshot)
            return
        backend = f"{synth_model}__{grader_model}".replace("/", "_").replace(":", "-")
        corpus_id = hashlib.sha256(json.dumps(self.outputs, sort_keys=True).encode()).hexdigest()[:12]
        self.path = ROOT / "data" / "sessions" / f"control-v1__{name}__{quote(gen, safe='')}__{backend}__{corpus_id}.json"
        if self.path.exists():
            self.load_snapshot(json.loads(self.path.read_text()))
            if self.status == "implementing":
                self.status, self.error = "error", "The server stopped during implementation. Run it again to resume."

    def load_snapshot(self, snapshot):
        self.grades = snapshot.get("grades", {})
        self.criteria = snapshot.get("criteria", [])
        self.candidates = snapshot.get("candidates", [])
        self.results = snapshot.get("results", {})
        self.status = snapshot.get("status", "idle")
        self.ffr_threshold = snapshot.get("ffr_threshold", self.ffr_threshold)
        self.error = snapshot.get("error", "")

    def snapshot(self):
        return {"grades": self.grades, "criteria": self.criteria, "candidates": self.candidates,
                "results": self.results, "status": self.status, "error": self.error,
                "ffr_threshold": self.ffr_threshold}

    def save(self):
        if self.path is None:
            return
        self.path.parent.mkdir(exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.snapshot()))
        tmp.replace(self.path)

    def set_criteria(self, criteria):
        with self.lock:
            if self.status == "implementing":
                raise ValueError("Wait for the current implementation to finish.")
            if self.criteria != criteria:
                self.criteria = criteria
                self.candidates, self.results = [], {}
                self.status, self.error = "idle", ""
                self.save()

    def grade_dict(self):
        return {o: g["grade"] for o, g in self.grades.items() if g.get("grade") in (0, 1)}
    def next_to_grade(self, policy="alternating"):
        scores = align.confidence_scores(self.results, [o["id"] for o in self.outputs]) if self.results else {o["id"]: 0 for o in self.outputs}
        order = align.sample(policy, scores, len(scores))
        return next((oid for oid in order if oid not in self.grades), None)
    def implement(self):
        with self.lock:
            if self.status == "implementing":
                return
            if not self.criteria:
                raise ValueError("Choose at least one criterion.")
            criteria = list(self.criteria)
            self.status, self.error = "implementing", ""
            self.candidates, self.results = [], {}
            self.save()

        def work():
            try:
                for criterion in criteria:
                    candidates = assertions.synthesize(criterion, self.prompt, [o["output"] for o in self.outputs[:3]],
                                                       model=self.synth_model, k=3)
                    for j, candidate in enumerate(candidates, 1):
                        candidate.update(id=f"{criterion['id']}_{j}", criterion_id=criterion["id"])
                        result = assertions.execute([candidate], self.outputs, grader_model=self.grader_model)
                        failed = sum(v is None for v in result[candidate["id"]].values())
                        if failed:
                            raise RuntimeError(f"{candidate['name']} returned no verdict on {failed} outputs. "
                                               "Check the model or revise the criterion, then retry.")
                        with self.lock:
                            self.candidates.append(candidate)
                            self.results.update(result)
                            self.save()
                with self.lock:
                    self.status = "done"
                    self.save()
            except Exception as exc:
                with self.lock:
                    self.status, self.error = "error", str(exc)
                    self.save()
        threading.Thread(target=work, daemon=True).start()
    def report(self):
        grades = self.grade_dict()
        sel = align.select_evalgen(self.candidates, self.results, grades, self.ffr_threshold) if grades and self.candidates else {"chosen": [], "detail": {}}
        agg = align.metrics(self.results, sel["chosen"], grades) if grades else {}
        per = {}
        for c in self.criteria:
            cands = [x for x in self.candidates if x["criterion_id"] == c["id"]]
            per[c["id"]] = []
            for x in cands:
                m = align.metrics(self.results, [x["id"]], grades) if grades else {}
                cm = {"tp": 0, "fp": 0, "fn": 0, "tn": 0}  # positive = flagged bad
                for o, g in grades.items():
                    f = self.results.get(x["id"], {}).get(o) == 0
                    cm[("tp" if g == 0 else "fp") if f else ("fn" if g == 0 else "tn")] += 1
                per[c["id"]].append({**x, "metrics": m, "confusion": cm, "selected": x["id"] in sel["chosen"],
                                     "selectivity": align.selectivity(self.results.get(x["id"], {}))})
        return {"chosen": sel["chosen"], "aggregate": agg, "per_criterion": per, "n_graded": len(grades)}
    def table(self):
        chosen = set(self.report()["chosen"]) if self.grades else set()
        cols = [c for c in self.candidates if (not chosen or c["id"] in chosen)]
        return {"columns": [{"id": c["id"], "name": c["name"], "criterion": c["criterion_id"]} for c in cols],
                "rows": [{"id": o["id"], "output": o["output"], "grade": self.grades.get(o["id"], {}).get("grade"),
                          "cells": {c["id"]: self.results.get(c["id"], {}).get(o["id"]) for c in cols}} for o in self.outputs]}

S: State = None

class ControlAPI:
    def get_control(self):
        if self.path == "/api/state":
            return self._json({"pipeline": self.state.name, "gen_model": self.state.gen, "prompt": self.state.prompt, "n_outputs": len(self.state.outputs), "criteria": self.state.criteria,
                               "candidates": [{k: v for k, v in c.items()} for c in self.state.candidates], "n_results": len(self.state.results),
                               "status": self.state.status, "error": self.state.error, "grader": self.state.grader_model, "grades": self.state.grades, "ffr_threshold": self.state.ffr_threshold, "cost_usd": llm.STATS["cost_usd"]})
        if self.path.startswith("/api/next"):
            oid = self.state.next_to_grade()
            if oid is None: return self._json({"done": True})
            o = self.state.by_id[oid]; return self._json({"id": oid, "vars": o["vars"], "output": o["output"], "n_graded": len(self.state.grades), "n_total": len(self.state.outputs)})
        if self.path.startswith("/api/output/"):
            o = self.state.by_id.get(self.path.rsplit("/", 1)[1]); return self._json(o or {}, 200 if o else 404)
        if self.path == "/api/report": return self._json(self.state.report())
        if self.path == "/api/table": return self._json(self.state.table())
        self._json({"error": "not found"}, 404)

    def post_json(self, body):
        if self.path == "/api/papers/learn":
            return self._json(papers.learn(body.get("examples"), self.state.synth_model))
        if self.path == "/api/papers/grade":
            return self._json(papers.grade(body.get("rubric"), body.get("text"), self.state.grader_model))
        if self.path == "/api/agent-grade":
            row = self.state.by_id[body["id"]]
            mode = "criteria" if self.state.criteria else "isolated"
            g = grader.grade_many(self.state.prompt, [row], self.state.grader_model, mode, self.state.criteria)[row["id"]]
            if g["grade"] is None:
                raise RuntimeError(g["feedback"])
            with self.state.lock:
                self.state.grades[row["id"]] = {**g, "source": self.state.grader_model}
                self.state.save()
            return self._json(g)
        if self.path in ("/api/criteria", "/api/criteria/suggest") and self.state.status == "implementing":
            return self._json({"error": "Wait for the current implementation to finish."}, 409)
        if self.path == "/api/grade":
            if body.get("id") not in self.state.by_id or body.get("grade") not in (0, 1):
                raise ValueError("Unknown output or grade.")
            with self.state.lock: self.state.grades[body["id"]] = {"grade": int(body["grade"]), "feedback": body.get("feedback", "")}; self.state.save()
            return self._json({"ok": True, "n_graded": len(self.state.grades)})
        if self.path == "/api/ungrade":
            with self.state.lock: self.state.grades.pop(body["id"], None); self.state.save()
            return self._json({"ok": True})
        if self.path == "/api/criteria/suggest":
            with self.state.lock:
                graded = [{"output": self.state.by_id[o]["output"], **g} for o, g in self.state.grades.items()]
            sug = crit_mod.suggest(self.state.prompt, model=self.state.synth_model, graded_examples=graded or None)
            self.state.set_criteria(sug)
            return self._json({"criteria": self.state.criteria})
        if self.path == "/api/criteria":          # user edits / adds / removes criteria
            criteria = [{"id": c.get("id") or f"u{i+1}", "title": c["title"], "description": c["description"],
                         "eval_type": c["eval_type"], "source": c.get("source", "user")}
                        for i, c in enumerate(body["criteria"])]
            if any(c["eval_type"] not in ("code", "llm") or not c["title"].strip() for c in criteria):
                raise ValueError("Choose a title and a valid evaluator type for every criterion.")
            if len(set(c["id"] for c in criteria)) != len(criteria):
                raise ValueError("Criterion IDs must be unique.")
            self.state.set_criteria(criteria)
            return self._json({"criteria": self.state.criteria})
        if self.path == "/api/implement":
            self.state.implement(); return self._json({"status": self.state.status})
        if self.path == "/api/threshold":
            threshold = float(body["ffr_threshold"])
            if not 0 <= threshold <= 1:
                raise ValueError("The threshold must be between zero and one.")
            with self.state.lock:
                self.state.ffr_threshold = threshold
                self.state.save()
            return self._json({"ok": True})
        self._json({"error": "not found"}, 404)

class H(ControlAPI, BaseHTTPRequestHandler):
    @property
    def state(self):
        return S

    def log_message(self, *a): pass
    def _json(self, obj, code=200):
        b = json.dumps(obj).encode(); self.send_response(code); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def _page(self, data, content_type):
        self.send_response(200)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = urlsplit(self.path).path.rstrip("/") or "/"
        pages = {"/": ("ui/index.html", "text/html"), "/index.html": ("ui/index.html", "text/html"),
                 "/control": ("ui/index.html", "text/html"), "/experiment": ("ui/experiment.html", "text/html"),
                 "/ui/sample-papers.json": ("ui/sample-papers.json", "application/json"),
                 "/ui/site.css": ("ui/site.css", "text/css"), "/ui/papers.js": ("ui/papers.js", "text/javascript"),
                 "/ui/control-session.js": ("ui/control-session.js", "text/javascript")}
        if path in pages:
            filename, content_type = pages[path]
            return self._page((ROOT / filename).read_bytes(), content_type)
        if path == "/api/papers/model":
            return self._json({"model": S.synth_model, "grader": S.grader_model, "max_pdf_bytes": MAX_PDF_BYTES})
        with S.lock:
            return self.get_control()

    def do_POST(self):
        try:
            origin = self.headers.get("Origin")
            if origin and urlsplit(origin).netloc != self.headers.get("Host"):
                return self._json({"error": "Cross-origin requests are disabled."}, 403)
            size = int(self.headers.get("Content-Length", 0))
            limit = MAX_PDF_BYTES if self.path == "/api/papers/pdf" else 2_000_000
            if not 0 <= size <= limit:
                return self._json({"error": "The file or request is too large."}, 413)
            raw = self.rfile.read(size)
            if self.path == "/api/papers/pdf":
                return self._json({"text": papers.pdf_text(raw)})
            if self.headers.get_content_type() != "application/json":
                return self._json({"error": "Expected a JSON request."}, 415)
            body = json.loads(raw or b"{}")
            if not isinstance(body, dict):
                raise ValueError("Expected a JSON object.")
            return self.post_json(body)
        except (ValueError, KeyError, TypeError) as exc:
            return self._json({"error": str(exc)}, 400)
        except RuntimeError as exc:
            return self._json({"error": str(exc)}, 502)

def main():
    global S
    ap = argparse.ArgumentParser(); ap.add_argument("--pipeline", choices=list(pipeline.PROMPTS), default="product"); ap.add_argument("--gen", default="haiku")
    ap.add_argument("--port", type=int, default=8765); ap.add_argument("--synth-model"); ap.add_argument("--grader-model")
    models = ap.add_mutually_exclusive_group()
    models.add_argument("--model", default=llm.DEFAULT_LIVE_MODEL, help="Model for live criteria and grading")
    models.add_argument("--local-model", help="Ollama model tag for live criteria and grading")
    a = ap.parse_args()
    model = "ollama/" + a.local_model if a.local_model else a.model
    S = State(a.pipeline, a.gen, a.synth_model or model, a.grader_model or model)
    server = ThreadingHTTPServer(("127.0.0.1", a.port), H)
    print(f"EvalAGenT on http://localhost:{a.port}  ({a.pipeline}, {len(S.outputs)} outputs)", file=sys.stderr)
    server.serve_forever()

if __name__ == "__main__": main()
