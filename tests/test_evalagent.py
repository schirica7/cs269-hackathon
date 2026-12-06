import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from evalgen import align, codex_model, control_study, papers, pipeline
from evalgen.delivery import deliver


class DeliveryTests(unittest.TestCase):
    def test_historical_pairing(self):
        raw, clean, changed, before, after = control_study.inputs()
        self.assertEqual(len(raw), len(clean))
        self.assertEqual({o["id"] for o in changed}, {i for i, g in before.items() if not g["grade"]})
        self.assertEqual(sum(g["grade"] for g in after.values()), 100)
        self.assertEqual(pipeline.load_outputs("medical", "haiku"), pipeline.control_outputs("medical", "haiku"))

    def test_markdown_and_shopping_notes_survive(self):
        for tail in ["## Fragrance notes\nJasmine.", "**Notes for you:**\nFollow the included instructions.",
                     "## Notes for your reviewer club\nShare your favorite scent.", "Customer review: I left out one step."]:
            text = "## Features\nBody.\n\n---\n\n" + tail
            self.assertEqual(deliver("product", text), text)
        text = "## Copy\n\n---\nI wrote this for you.\n\n## How to use\nApply once."
        self.assertEqual(deliver("product", text), text)

    def test_labeled_tail_without_divider(self):
        base = "## Features\nUse it at home.\n\n---\n\n## Buy now\nOrder today."
        raw = base + "\r\n\r\n**Notes for your review:**\r\nI omitted the duplicate listing."
        self.assertEqual(deliver("product", raw), base)
        self.assertEqual(deliver("product", base), base)

    def test_fresh_control_batch_keeps_raw_text_and_uses_delivery_for_grading(self):
        raw = "## Body\nOrder today.\n\n---\n\nI left out the price."
        row = {"id": "p", "vars": {"document": "A sample product"}}
        with tempfile.TemporaryDirectory() as tmp, patch.object(pipeline, "ROOT", Path(tmp)), \
             patch.object(pipeline, "load_inputs", return_value=[row]), \
             patch.object(pipeline.llm, "complete_many", return_value=[{"text": raw}]):
            generated = pipeline.run("product", "ollama/test", control=True)
            self.assertEqual(generated[0]["raw_output"], raw)
            self.assertFalse(pipeline.outputs_path("product", "ollama/test").exists())
            self.assertEqual(pipeline.control_outputs("product", "ollama/test")[0]["output"], "## Body\nOrder today.")

    def test_empty_class_is_undefined_in_report(self):
        scores = align.metrics({"a": {"x": 0}}, ["a"], {"x": 1})
        report = control_study.reportable(scores)
        self.assertIsNone(report["alignment"])
        self.assertIsNone(report["coverage"])
        self.assertEqual(report["ffr"], 1)


class CodexModelTests(unittest.TestCase):
    @patch("evalgen.codex_model.subprocess.run")
    def test_structured_request_passes_text_over_stdin(self, run):
        schema = papers.CHECK
        answer = {"passed": True, "reason": "The paper includes a comparison."}

        def finish(cmd, **kwargs):
            self.assertEqual(cmd[cmd.index("--model") + 1], "gpt-6.2-sol")
            self.assertIn("--ephemeral", cmd)
            self.assertNotIn("Paper text", cmd)
            self.assertIn("Paper text", kwargs["input"])
            schema_file = Path(cmd[cmd.index("--output-schema") + 1])
            self.assertEqual(json.loads(schema_file.read_text()), schema)
            answer_file = Path(cmd[cmd.index("--output-last-message") + 1])
            answer_file.write_text(json.dumps(answer))
            return subprocess.CompletedProcess(cmd, 0)

        run.side_effect = finish
        result = codex_model.complete("gpt-6.2-sol", "Paper text", "Grade the paper.", schema, None)
        self.assertEqual(result["model"], "codex/gpt-6.2-sol")
        self.assertEqual(result["structured"], answer)


class PaperTests(unittest.TestCase):
    examples = [{"label": "good", "text": "A measured comparison."}, {"label": "bad", "text": "A bare claim."}]
    rule = {"title": "Comparison", "test": "Includes a measured comparison.", "basis": "Example 1 supplies one."}

    @patch("evalgen.papers.llm.complete")
    def test_learn_then_grade_with_frozen_tests(self, complete):
        complete.return_value = {"structured": {"criteria": [self.rule]}}
        rubric = papers.learn(self.examples, "mock")
        prompt = complete.call_args.args[0]
        self.assertTrue(all(e["text"] in prompt and e["label"] in prompt for e in self.examples))
        complete.return_value = {"structured": {"c1": {"passed": False, "reason": "No comparison."}}}
        result = papers.grade(rubric, "Only a conclusion.", "mock")
        prompt = complete.call_args.args[0]
        self.assertIn(self.rule["test"], prompt)
        self.assertTrue(all(e["text"] not in prompt for e in self.examples))
        self.assertFalse(result["good"])
        self.assertFalse(complete.call_args.kwargs["use_cache"])
        with self.assertRaisesRegex(ValueError, "calibration example"):
            papers.grade(rubric, "A  measured\ncomparison.", "mock")
        self.assertEqual(complete.call_count, 2)

    def test_both_labels_and_distinct_texts_required(self):
        with self.assertRaisesRegex(ValueError, "both"):
            papers.learn([dict(x, label="good") for x in self.examples], "mock")
        with self.assertRaisesRegex(ValueError, "twice"):
            papers.learn([self.examples[0], dict(self.examples[0], label="bad")], "mock")

    @patch("evalgen.papers.llm.complete")
    def test_long_paper_evidence_reads_every_section(self, complete):
        complete.return_value = {"structured": {"notes": "Evidence."}}
        text = "word " * 2500 + "final result"
        papers.evidence("mock", text, 5000, "results")
        parts = [json.loads(call.args[0].split("\n\n", 1)[1])["excerpt"] for call in complete.call_args_list]
        self.assertEqual("".join(parts), text)


if __name__ == "__main__":
    unittest.main()
