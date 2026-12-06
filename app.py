"""Vercel's WSGI entry point. The local CLI server lives in evalgen.server."""
import hmac
import os
from pathlib import Path

from flask import Flask, jsonify, redirect, request, send_from_directory
from werkzeug.exceptions import HTTPException

from evalgen import papers
from evalgen.hosted import BrowserControl, BrowserState

UI = Path(__file__).resolve().parent / "ui"
app = Flask(__name__, static_folder=None)
MAX_PDF_BYTES = 4_000_000
app.config["MAX_CONTENT_LENGTH"] = MAX_PDF_BYTES


def model_name():
    return "openai/" + os.getenv("OPENAI_MODEL", "gpt-6.2-sol")


@app.before_request
def require_access():
    password = os.getenv("EVALAGENT_ACCESS_CODE", "")
    if not password:
        if os.getenv("OPENAI_API_KEY"):
            return jsonify(error="Set EVALAGENT_ACCESS_CODE before enabling hosted model calls."), 503
        return None
    auth = request.authorization
    if not auth or auth.type != "basic" or auth.username != "evalagent" or not hmac.compare_digest(
        (auth.password or "").encode(), password.encode()
    ):
        response = jsonify(error="Sign in as evalagent with the site's access code.")
        response.headers["WWW-Authenticate"] = 'Basic realm="EvalAGenT", charset="UTF-8"'
        return response, 401
    return None


@app.after_request
def prevent_cache(response):
    response.headers["Cache-Control"] = "private, no-store"
    return response


@app.errorhandler(HTTPException)
def request_error(exc):
    return jsonify(error=exc.description), exc.code


@app.errorhandler(ValueError)
@app.errorhandler(TypeError)
@app.errorhandler(KeyError)
def invalid_input(exc):
    return jsonify(error=str(exc)), 400


@app.errorhandler(RuntimeError)
def model_error(exc):
    return jsonify(error=str(exc)), 502


@app.get("/")
def home():
    return redirect("/control")


@app.get("/control")
@app.get("/experiment")
def page():
    if request.path == "/experiment":
        return send_from_directory(UI, "experiment.html")
    source = (UI / "index.html").read_text(encoding="utf-8")
    return source.replace("<body>", '<body data-hosted="true">', 1)


@app.get("/ui/<path:name>")
def assets(name):
    if name not in ("site.css", "papers.js", "control-session.js", "sample-papers.json"):
        return jsonify(error="Not found."), 404
    return send_from_directory(UI, name)


@app.get("/api/papers/model")
def paper_model():
    return {"model": model_name(), "grader": model_name(), "max_pdf_bytes": MAX_PDF_BYTES}


@app.post("/api/papers/pdf")
def extract_pdf():
    if request.mimetype != "application/pdf":
        return jsonify(error="Choose a PDF file."), 415
    return {"text": papers.pdf_text(request.get_data())}


@app.post("/api/papers/learn")
def learn_paper_rubric():
    return papers.learn(request_object().get("examples"), model_name())


@app.post("/api/papers/grade")
def grade_paper():
    body = request_object()
    return papers.grade(body.get("rubric"), body.get("text"), model_name())


@app.post("/api/control/<path:operation>")
def control(operation):
    body = request_object()
    snapshot = body.get("session", {})
    payload = body.get("input", {})
    if not isinstance(snapshot, dict) or not isinstance(payload, dict):
        raise ValueError("Expected a control session and input.")
    state = BrowserState(model_name(), snapshot)
    result, code = BrowserControl(state, operation).dispatch(payload)
    return jsonify(data=result, session=state.snapshot()), code


def request_object():
    body = request.get_json()
    if not isinstance(body, dict):
        raise ValueError("Expected a JSON object.")
    return body
