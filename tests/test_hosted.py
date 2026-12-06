import base64
import io
import json
import os
import unittest
from unittest.mock import patch

from app import app


class HostedTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"OPENAI_API_KEY": "test-key", "EVALAGENT_ACCESS_CODE": "test-code"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = app.test_client()
        credentials = base64.b64encode(b"evalagent:test-code").decode()
        self.headers = {"Authorization": "Basic " + credentials}

    @staticmethod
    def openai_fixture(request, timeout):
        payload = json.loads(request.data)
        assert payload["model"] == "gpt-6.2-sol" and payload["store"] is False
        assert request.headers["Authorization"] == "Bearer test-key"
        schema = payload["text"]["format"]["schema"]["properties"]
        if "text" in schema:
            answer = {"text": "A new synthetic study compares two groups."}
        elif "criteria" in schema:
            answer = {"criteria": [{"title": "Evidence", "test": "Includes a comparison.",
                                    "basis": "Example 1 compares groups."}]}
        else:
            answer = {label: {"passed": True, "reason": "Compares groups."} for label in schema}
        return io.BytesIO(json.dumps({"status": "completed", "output": [{"type": "message",
            "content": [{"type": "output_text", "text": json.dumps(answer)}]}]}).encode())

    def test_routes_and_access(self):
        self.assertEqual(self.client.get("/control").status_code, 401)
        self.assertEqual(self.client.get("/experiment").status_code, 401)
        for path in ("/control", "/experiment"):
            with self.client.get(path, headers=self.headers) as response:
                self.assertEqual(response.status_code, 200)
                self.assertIn(b"Revise rubric", response.data)
                self.assertIn(b"Post-task survey", response.data)
                self.assertNotIn(b"/control/study", response.data)
        self.assertEqual(self.client.get("/", headers=self.headers).location, "/control")
        for path in ("/product", "/index.html", "/control/study"):
            self.assertEqual(self.client.get(path, headers=self.headers).status_code, 404)
        response = self.client.post("/api/control/state", headers=self.headers, json={})
        self.assertEqual(response.status_code, 404)

    @patch("evalgen.openai_model.urlopen", side_effect=openai_fixture.__func__)
    def test_paper_rubric_and_grade_use_openai_schema(self, _model):
        response = self.client.post("/api/papers/learn", headers=self.headers, json={"examples": [
            {"label": "good", "text": "We found 12% improvement over control."},
            {"label": "bad", "text": "We made it better."}
        ]})
        self.assertEqual(response.status_code, 200, response.json)
        rubric = response.json
        self.assertEqual(rubric["learned_by"], "openai/gpt-6.2-sol")
        assessment = self.client.post("/api/papers/grade", headers=self.headers, json={
            "rubric": rubric, "text": "We recorded a higher count than the control."})
        self.assertEqual(assessment.status_code, 200, assessment.json)
        self.assertTrue(assessment.json["good"])

    @patch("evalgen.openai_model.urlopen", side_effect=openai_fixture.__func__)
    def test_paper_control_and_experiment_can_revise_and_regrade(self, api):
        for action, params in [
            ("start", {"brief": "Assess the evidence in the abstracts."}),
            ("learn", {"examples": [{"label": "good", "text": "Comparison study."},
                                   {"label": "bad", "text": "Unfounded claim."}]})
        ]:
            initial = self.client.post("/api/papers/" + action, headers=self.headers, json=params).json
            with self.subTest(action=action):
                self.assertEqual(initial["source"], "brief" if action == "start" else "examples")
                revised = self.client.post("/api/papers/revise", headers=self.headers, json={
                    "rubric": initial,
                    "criteria": [{"title": "Measured outcome", "test": "Reports a numerical result.",
                                  "basis": "Revised by the participant."}]
                })
                self.assertEqual(revised.status_code, 200)
                self.assertEqual(revised.json["example_hashes"], initial["example_hashes"])
                self.assertEqual(revised.json["criteria"][0]["title"], "Measured outcome")
                grade = self.client.post("/api/papers/grade", headers=self.headers,
                                         json={"rubric": revised.json, "text": "We observed a 21% improvement."})
                self.assertEqual(grade.json["checks"][0]["title"], "Measured outcome")
                prompt = json.loads(api.call_args.args[0].data)["input"]
                self.assertIn("Reports a numerical result.", prompt)
                self.assertNotIn("Comparison study.", prompt)
        paper = self.client.post("/api/papers/generate", headers=self.headers,
                                 json={"brief": "Write a synthetic research abstract."})
        self.assertEqual(paper.status_code, 200)
        self.assertTrue(paper.json["text"])
