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
        if "candidates" in schema:
            answer = {"candidates": [{"name": "Heading check", "prompt": "Pass if {output} has a heading."}]}
        elif "criteria" in schema:
            answer = {"criteria": [{"title": "Evidence", "test": "Includes a comparison.",
                                    "basis": "Example 1 compares groups."}]}
        elif "good" in schema:
            answer = {"good": True, "feedback": "Matches the prompt."}
        elif next(iter(schema)).startswith("item"):
            answer = {label: dict.fromkeys(check["properties"], True) for label, check in schema.items()}
        else:
            answer = {label: {"passed": True, "reason": "Compares groups."} for label in schema}
        return io.BytesIO(json.dumps({"status": "completed", "output": [{"type": "message",
            "content": [{"type": "output_text", "text": json.dumps(answer)}]}]}).encode())

    def control(self, action, session=None, data=None):
        response = self.client.post("/api/control/" + action, headers=self.headers,
                                    json={"session": session or {}, "input": data or {}})
        self.assertEqual(response.status_code, 200, response.json)
        return response.json["data"], response.json["session"]

    def test_routes_and_access(self):
        self.assertEqual(self.client.get("/control").status_code, 401)
        self.assertEqual(self.client.get("/experiment").status_code, 401)
        for path in ("/control", "/experiment"):
            response = self.client.get(path, headers=self.headers)
            self.assertEqual(response.status_code, 200)
            self.assertNotIn(b"/control/study", response.data)
        self.assertEqual(self.client.get("/control/study", headers=self.headers).status_code, 404)

    @patch("evalgen.openai_model.urlopen", side_effect=openai_fixture.__func__)
    def test_control_resumes_from_browser_session(self, _model):
        selected = {"criteria": [{"title": "Heading", "description": "Includes a heading.", "eval_type": "code"}]}
        data, session = self.control("criteria", data=selected)
        self.assertEqual(data["criteria"][0]["eval_type"], "llm")
        data, session = self.control("implement", session)
        self.assertEqual(data["status"], "implementing")
        data, session = self.control("implement-step", session)
        self.assertEqual(data["status"], "done")
        self.assertEqual(len(next(iter(session["results"].values()))), 100)
        item, _ = self.control("next", session)
        _, session = self.control("agent-grade", session, {"id": item["id"]})
        report, _ = self.control("report", session)
        self.assertEqual(report["n_graded"], 1)
        self.assertEqual(len(report["chosen"]), 1)
        blank, _ = self.control("report")
        self.assertEqual(blank["n_graded"], 0)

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
