"""Paired replay of the archived generator outputs. See results/control/README.md."""
import argparse
import hashlib
import json
import tempfile
from pathlib import Path

from . import assertions, criteria, experiments as exp, grader, pipeline
from .delivery import deliver

OUT = exp.RES / "control"
NAME = "product"
PROMPT = pipeline.PROMPTS[NAME]
THRESHOLD = exp.PAPER[NAME]["ffr_threshold"]


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as tmp:
        json.dump(obj, tmp, indent=1)
        tmp.write("\n")
    Path(tmp.name).replace(path)


def inputs():
    raw = pipeline.load_outputs(NAME, "haiku")
    clean = [{**r, "output": deliver(NAME, r["output"])} for r in raw]
    changed = [c for r, c in zip(raw, clean) if r["output"] != c["output"]]
    reviews = json.loads((OUT / "review.json").read_text())
    if set(reviews) != {r["id"] for r in changed}:
        raise ValueError("The changed outputs need a new reference review")
    for r in changed:
        if hashlib.sha256(r["output"].encode()).hexdigest() != reviews[r["id"]]["text_sha256"]:
            raise ValueError(f"Reference review is stale for {r['id']}")
    original_truth = exp.load_grades(NAME)
    if set(original_truth) != {r["id"] for r in raw} or len(raw) != len(original_truth):
        raise ValueError("Reference grades must cover every product exactly once.")
    return raw, clean, changed, original_truth, {**original_truth, **reviews}


def replay_archive(name):
    reference = exp.load_grades(name)
    bundle = exp.load_bundle(name)
    grades = {o: g["grade"] for o, g in reference.items()}
    replay = exp.score_e1(name, bundle, grades)
    original = json.loads((exp.RES / f"e1_{name}.json").read_text())
    if replay != original:
        raise RuntimeError(f"{name} baseline differs from the archive")
    result = {k: replay["evalgen_16"][k] for k in ("coverage", "ffr", "alignment")}
    archived_e2 = json.loads((exp.RES / f"e2_{name}.json").read_text())["agents"]
    for config, archived in archived_e2.items():
        agent = exp.load_grades(name, who="agent-" + config.replace("/", "-"))
        if exp.score_e2_agent(bundle, reference, agent, exp.PAPER[name]["ffr_threshold"]) != archived:
            raise RuntimeError(f"{name} {config} E2 differs from the archive")
    result["e2_configs_reproduced"] = list(archived_e2)
    rows = pipeline.load_outputs(name, "haiku")
    isolated = exp.load_grades(name, who="agent-sonnet-isolated")
    orders = (rows, list(reversed(rows)))
    forward, reverse = (grader.grade_many(pipeline.PROMPTS[name], order, "sonnet", "sequential", cache_only=True)
                        for order in orders)
    replay_e3 = exp.score_e3(name, "sonnet", rows, grades, {o: g["grade"] for o, g in isolated.items()}, forward, reverse)
    if replay_e3 != json.loads((exp.RES / f"e3_{name}.json").read_text()):
        raise RuntimeError(f"{name} E3 differs from the archive")
    result["e3_reproduced"] = True
    by_id = {r["id"]: r for r in rows}
    bad = [{"output": by_id[o]["output"], **g} for o, g in reference.items() if g["grade"] == 0][:8]
    suggestions = {k: criteria.suggest(pipeline.PROMPTS[name], graded_examples=examples, cache_only=True)
                   for k, examples in (("infer", None), ("grade_first", bad))}
    if {"pipeline": name, **suggestions} != json.loads((exp.RES / f"criteria_{name}.json").read_text()):
        raise RuntimeError(f"{name} criteria suggestions differ from the archive")
    result["criteria_reproduced"] = True
    return result


def prepare():
    raw, clean, changed, original_truth, truth = inputs()
    b = exp.load_bundle(NAME)
    code = [c for c in b["candidates"] if c["type"] == "code"]
    updated = assertions.execute(code, changed)
    require_complete(updated, changed)
    write(OUT / "code_updates.json", updated)
    result = {name: replay_archive(name) for name in ("medical", NAME)}
    gradefirst = exp.score_e1(NAME, exp.load_bundle(NAME, label="gradefirst"),
                              {o: g["grade"] for o, g in original_truth.items()})
    if gradefirst != json.loads((exp.RES / "e1_product_gradefirst.json").read_text()):
        raise RuntimeError("Product Grade First E1 differs from the archive")
    result["product"]["grade_first_alignment_16"] = gradefirst["evalgen_16"]["alignment"]
    result.update(raw_good=sum(g["grade"] for g in original_truth.values()),
                  delivered_good=sum(g["grade"] for g in truth.values()), n=len(clean),
                  changed=[r["id"] for r in changed])
    # Directly measure the delivery detector against the mixed original labels.
    detected = {r["id"]: int(r["output"] == c["output"]) for r, c in zip(raw, clean)}
    result["detector_on_raw"] = exp.align.metrics({"gate": detected}, ["gate"],
                                                  {o: g["grade"] for o, g in original_truth.items()})
    # Freeze the actual original 16-grade selection. Its known false failures
    # survive the delivery change because the other 92 inputs are identical.
    original_e1 = json.loads((exp.RES / "e1_product.json").read_text())
    selected = original_e1["evalgen_16"]["chosen"]
    edited = set(result["changed"])
    fixed = sum(exp.align.set_fails(b["results"], selected, o) for o in truth if o not in edited)
    deterministic = [cid for cid in selected if cid in updated]
    already_failed = sum(exp.align.set_fails(updated, deterministic, o) for o in edited)
    unknown = len(edited) - already_failed if len(deterministic) < len(selected) else 0
    result["original_selection_on_delivered"] = {"chosen": selected, "n": len(truth),
        "known_false_fails": fixed + already_failed, "unresolved": unknown,
        "ffr_bounds": [(fixed + already_failed) / len(truth), (fixed + already_failed + unknown) / len(truth)]}
    result["archived_agent_ffr_bounds"] = {}
    for config in result["product"]["e2_configs_reproduced"]:
        agent = exp.load_grades(NAME, who="agent-" + config.replace("/", "-"))
        known = sum(agent[o]["grade"] == 0 for o in truth if o not in edited)
        result["archived_agent_ffr_bounds"][config] = [known / len(truth), (known + len(edited)) / len(truth)]
    write(OUT / "replay.json", result)


def require_complete(results, rows):
    for cid, values in results.items():
        if set(values) != {r["id"] for r in rows} or any(v not in (0, 1) for v in values.values()):
            raise RuntimeError(f"Incomplete results for {cid}. Retry after checking the model connection.")


def reportable(value):
    # Keep the legacy zero convention inside selection for identical tie-breaking.
    if isinstance(value, list):
        return [reportable(x) for x in value]
    if not isinstance(value, dict):
        return value
    result = {k: reportable(v) for k, v in value.items()}
    if result.get("n_good") == 0:
        for k in ("ffr", "alignment"):
            if k in result:
                result[k] = None
    if result.get("n_bad") == 0:
        for k in ("coverage", "alignment"):
            if k in result:
                result[k] = None
        if "sampling" in result:
            result["sampling"] = {p: [None] * len(v) for p, v in result["sampling"].items()}
    return result


def run(model, phase, score_only, arm_filter="both"):
    raw, clean, _, original_truth, clean_truth = inputs()
    data = OUT / model.replace("/", "_").replace(":", "-")
    code_updates = json.loads((OUT / "code_updates.json").read_text())
    for arm, rows, truth in (("raw", raw, original_truth), ("delivered", clean, clean_truth)):
        if arm_filter not in ("both", arm):
            continue
        directory = data / arm
        b = exp.load_bundle(NAME)
        if arm == "delivered":
            for cid, values in code_updates.items():
                b["results"][cid].update(values)

        def measure(key, compute):
            path = directory / f"{key}.json"
            if score_only:
                return json.loads(path.read_text())
            values = compute()
            write(path, values)
            return values

        if phase in ("suggest", "all"):
            def suggest():
                by_id = {r["id"]: r for r in rows}
                bad_ids = [o for o, g in truth.items() if g["grade"] == 0][:8]
                examples = [{"output": by_id[o]["output"], **truth[o]} for o in bad_ids]
                return {"bad_example_ids": bad_ids, "infer": criteria.suggest(PROMPT, model=model),
                        "grade_first": criteria.suggest(PROMPT, model=model, graded_examples=examples)}
            measure("suggestions", suggest)
        llms = [c for c in b["candidates"] if c["type"] == "llm"]
        if phase in ("e1", "e2", "all"):
            if phase == "e2":
                linguistic = json.loads((directory / "assertions.json").read_text())
            else:
                def evaluate():
                    values = assertions.execute(llms, rows, grader_model=model, workers=1)
                    require_complete(values, rows)
                    return values
                linguistic = measure("assertions", evaluate)
            if set(linguistic) != {c["id"] for c in llms}:
                raise ValueError("Saved language assertion matrix is incomplete.")
            require_complete(linguistic, rows)
            b["results"].update(linguistic)
            grades = {o: g["grade"] for o, g in truth.items()}
            e1 = exp.score_e1(NAME, b, grades)
            write(directory / "e1.json", reportable(e1))
        if phase in ("e2", "e3", "all"):
            def judge(mode, order):
                ag = grader.grade_many(PROMPT, order, model=model, mode=mode, criteria=b["criteria"], workers=1)
                require_complete({"agent": {o: g["grade"] for o, g in ag.items()}}, order)
                return ag
            isolated = measure("isolated", lambda: judge("isolated", rows))
        if phase in ("e2", "all"):
            explicit = measure("criteria", lambda: judge("criteria", rows))
            e2 = {mode: exp.score_e2_agent(b, truth, ag, THRESHOLD)
                  for mode, ag in (("isolated", isolated), ("criteria", explicit))}
            write(directory / "e2.json", reportable(e2))
        if phase in ("e3", "all"):
            forward = measure("forward", lambda: judge("sequential", rows))
            reverse = measure("reverse", lambda: judge("sequential", list(reversed(rows))))
            e3 = exp.score_e3(NAME, model, rows, {o: g["grade"] for o, g in truth.items()},
                              {o: g["grade"] for o, g in isolated.items()}, forward, reverse)
            write(directory / "e3.json", e3)
        print(f"{model} {arm} {phase} complete", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("phase", choices=["prepare", "suggest", "e1", "e2", "e3", "all"])
    ap.add_argument("--arm", choices=["both", "raw", "delivered"], default="both")
    ap.add_argument("--model", default="ollama/qwen2.5:3b")
    ap.add_argument("--score-only", action="store_true", help="Read saved per-output judgments without inference")
    args = ap.parse_args()
    if args.phase == "prepare":
        prepare()
    else:
        run(args.model, args.phase, args.score_only, args.arm)
