import logging
import atexit
import threading
import time
from collections import OrderedDict, deque

from flask import Blueprint, current_app, jsonify, render_template, request

from services.rag_service import RAGService
from services.sources import SOURCE_MAP, SOURCE_CATALOG, SCRIPTURE_LABELS, KANDAS, normalize_kanda

logger = logging.getLogger(__name__)
main_bp = Blueprint("main", __name__)
_service_lock = threading.Lock()
_rate_lock = threading.Lock()


def get_service():
    with _service_lock:
        if "rag_service" not in current_app.extensions:
            current_app.extensions["rag_service"] = RAGService()
            atexit.register(current_app.extensions["rag_service"].close)
        return current_app.extensions["rag_service"]


def search_limited():
    limit = current_app.config["SEARCH_RATE_LIMIT"]
    if limit <= 0:
        return False
    now = time.monotonic()
    window = current_app.config["SEARCH_RATE_WINDOW_SECONDS"]
    with _rate_lock:
        visitors = current_app.extensions.setdefault("search_visitors", OrderedDict())
        while visitors:
            first = next(iter(visitors))
            if visitors[first][-1] > now - window:
                break
            visitors.popitem(last=False)
        key = request.remote_addr or "unknown"
        timestamps = visitors.pop(key, deque())
        while timestamps and timestamps[0] <= now - window:
            timestamps.popleft()
        limited = len(timestamps) >= limit
        if not limited:
            timestamps.append(now)
        visitors[key] = timestamps
        if len(visitors) > 10000:
            visitors.popitem(last=False)
        return limited


@main_bp.route("/")
def index():
    return render_template("index.html", scripture_labels=SCRIPTURE_LABELS, kandas=KANDAS,
                           max_question_length=current_app.config["MAX_QUESTION_LENGTH"],
                           source_settings={"sources": SOURCE_CATALOG,
                                            "max_question_length": current_app.config["MAX_QUESTION_LENGTH"],
                                            "request_timeout_ms": int(current_app.config["REQUEST_TIMEOUT_SECONDS"] * 1000) + 5000})


@main_bp.route("/.well-known/appspecific/com.chrome.devtools.json")
def chrome_devtools_probe():
    return "", 204


@main_bp.route("/api/search", methods=["POST"])
def api_search():
    data = request.get_json()
    if not isinstance(data, dict) or not isinstance(data.get("question"), str):
        return jsonify(status="invalid_request", error="Provide a JSON object with a text question."), 400
    question = data["question"].strip()
    previous = data.get("previous_question")
    if previous is not None and (not isinstance(previous, str) or len(previous) > current_app.config["MAX_QUESTION_LENGTH"]):
        return jsonify(status="invalid_request", error="Invalid previous question."), 400
    if not question or len(question) > current_app.config["MAX_QUESTION_LENGTH"]:
        return jsonify(status="invalid_request", error="Enter a question within the allowed length."), 400
    source = data.get("source_filter")
    if source == "":
        source = None
    if source is not None and (not isinstance(source, str) or source not in SOURCE_MAP):
        return jsonify(status="invalid_request", error="Choose a supported source filter."), 400
    if search_limited():
        return jsonify(status="rate_limited", error="Too many questions. Please try again shortly."), 429, {"Retry-After": "60"}
    deadline = time.monotonic() + current_app.config["REQUEST_TIMEOUT_SECONDS"]
    try:
        context = {"previous_question": previous} if previous else {}
        result = get_service().search_and_answer(question, SOURCE_MAP.get(source), deadline=deadline, **context)
        status_code = 503 if result["status"].endswith("unavailable") else 200
        if result["status"] == "invalid_request":
            status_code = 400
        if result["status"] == "ambiguous":
            status_code = 409
        if result["status"] == "citation_invalid":
            status_code = 502
        return jsonify(result), status_code
    except Exception:
        logger.error("Search request failed")
        return jsonify(status="service_unavailable", error="Search is temporarily unavailable."), 503


@main_bp.route("/api/verse/<chapter>/<verse>")
def api_get_verse(chapter, verse):
    if len(chapter) > 4 or len(verse) > 6 or not chapter.isdecimal() or not verse.isdecimal() or not 0 < int(chapter) <= 1000 or not 0 < int(verse) <= 100000:
        return jsonify(status="invalid_request", error="Enter a supported positive chapter and verse number."), 400
    scripture = request.args.get("scripture", "gita")
    kanda = request.args.get("kanda", "")
    if scripture not in ("gita", "ramayana"):
        return jsonify(status="invalid_request", error="Choose Gita or Ramayana for verse lookup."), 400
    if kanda:
        try:
            kanda = normalize_kanda(kanda)
        except ValueError:
            return jsonify(status="invalid_request", error="Choose a supported kanda."), 400
    if scripture == "gita" and kanda:
        return jsonify(status="invalid_request", error="Kanda selection applies to Ramayana lookup."), 400
    result = get_service().search_by_verse(str(int(chapter)), str(int(verse)), scripture=scripture, kanda=kanda)
    status_code = 503 if result.get("status", "").endswith("unavailable") else 200
    if result.get("status") == "ambiguous":
        status_code = 409
    return jsonify(result), status_code


@main_bp.route("/api/sources")
def api_sources():
    return jsonify(sources=SOURCE_CATALOG, kandas=KANDAS)


@main_bp.route("/api/stats")
def api_stats():
    return jsonify(get_service().get_database_stats())


@main_bp.route("/api/ready")
def api_ready():
    stats = get_service().get_database_stats()
    ready = stats["status"] == "available" and stats["total_documents"] > 0
    return jsonify({**stats, "ready": ready}), 200 if ready else 503
