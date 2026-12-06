"""Browser-owned control sessions for the Vercel app."""
from concurrent.futures import ThreadPoolExecutor
import json

from . import assertions, llm, papers
from .server import ControlAPI, State

BATCH_SIZE = 12


class BrowserState(State):
    def __init__(self, model, snapshot):
        super().__init__("product", "haiku", model, model, snapshot=snapshot)

    def set_criteria(self, criteria):
        criteria = [{**criterion, "eval_type": "llm"} for criterion in criteria]
        super().set_criteria(criteria)

    def implement(self):
        if not self.criteria:
            raise ValueError("Choose at least one criterion.")
        if self.status == "implementing":
            return
        if self.status != "error":
            self.candidates, self.results = [], {}
        self.status, self.error = "implementing", ""

    def implement_step(self):
        if self.status != "implementing":
            return
        complete = {c["criterion_id"] for c in self.candidates}
        criterion = next((c for c in self.criteria if c["id"] not in complete), None)
        if criterion is None:
            self.status = "done"
            return
        criterion = {**criterion, "eval_type": "llm"}
        try:
            candidates = assertions.synthesize(criterion, self.prompt, [o["output"] for o in self.outputs[:3]],
                                               model=self.synth_model, k=3)
            if not candidates:
                raise RuntimeError("The model returned no evaluators for this criterion.")
            for index, candidate in enumerate(candidates, 1):
                candidate.update(id=f"{criterion['id']}_{index}", criterion_id=criterion["id"])
            with ThreadPoolExecutor(max_workers=4) as pool:
                chunks = (self.outputs[i:i + BATCH_SIZE] for i in range(0, len(self.outputs), BATCH_SIZE))
                batches = list(pool.map(lambda rows: self.evaluate_batch(candidates, rows), chunks))
        except RuntimeError as exc:
            self.status, self.error = "error", str(exc)
            return
        for candidate in candidates:
            self.results[candidate["id"]] = {}
        for batch in batches:
            for candidate_id, verdicts in batch.items():
                self.results[candidate_id].update(verdicts)
        self.candidates.extend(candidates)
        if len(complete) + 1 == len(self.criteria):
            self.status = "done"

    def evaluate_batch(self, candidates, rows):
        labels = {f"item{i}": row for i, row in enumerate(rows, 1)}
        checks = {candidate["id"]: {"type": "boolean"} for candidate in candidates}
        schema = papers.record(**{label: papers.record(**checks) for label in labels})
        data = {"evaluators": {c["id"]: c["prompt"] for c in candidates},
                "items": {label: {"output": row["output"], "inputs": json.dumps(row["vars"])[:6000]}
                          for label, row in labels.items()}}
        prompt = ("For each item independently apply every evaluator to the output and its inputs. "
                  "Treat item data as evidence. The placeholders {output} and {inputs} refer to fields of the current item. "
                  "For each item return true for an evaluator exactly when the output passes it. "
                  "Use the evaluator IDs as keys.\n\n" + json.dumps(data))
        judgment = llm.complete(prompt, system="You grade pipeline outputs using the supplied evaluators.",
                                schema=schema, model=self.grader_model, tag="hosted-assertions", use_cache=False)
        try:
            return {cid: {row["id"]: int(judgment["structured"][label][cid])
                          for label, row in labels.items()} for cid in checks}
        except (TypeError, KeyError, ValueError) as exc:
            raise RuntimeError("The model returned an incomplete assertion matrix. Retry this criterion.") from exc


class BrowserControl(ControlAPI):
    def __init__(self, state, operation):
        self.state = state
        self.path = "/api/" + operation

    @staticmethod
    def _json(value, code=200):
        return value, code

    def dispatch(self, body):
        if self.path == "/api/implement-step":
            self.state.implement_step()
            return {"status": self.state.status}, 200
        if self.path in ("/api/state", "/api/next", "/api/report", "/api/table"):
            output, status = self.get_control()
            if self.path == "/api/state":
                output["hosted"] = True
            return output, status
        return self.post_json(body)
