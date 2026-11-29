import json
from pathlib import Path
from unittest.mock import Mock

from app import create_app
from backend_chatbot import BackendChatbot
from config import Config
from services.rag_service import RAGService


def test_unavailable_index_readiness_and_verse_status(tmp_path, monkeypatch):
    monkeypatch.setattr(Config, "INDEX_DIR", tmp_path / "absent")
    client = create_app({"TESTING": True}).test_client()
    assert client.get("/api/ready").status_code == 503
    assert client.get("/api/verse/1/1").status_code == 503
    assert client.get("/api/stats").json["status"] == "unavailable"
    assert not (tmp_path / "absent").exists()


def test_home_has_scripture_controls_and_accessible_markup():
    client = create_app({"TESTING": True}).test_client()
    page = client.get("/")
    assert page.status_code == 200
    for fragment in (b'data-val="gita"', b'id="verseScripture"', b'id="verseKanda"',
                     b'role="dialog"', b'aria-modal="true"', b'id="sourceSettings"',
                     b'id="cancelRequest"', b'aria-pressed="false"'):
        assert fragment in page.data
    assert b"Mixtral 8x7B" not in page.data


def test_cli_reads_sources_from_shared_response(capsys):
    service = Mock()
    service.search_and_answer.return_value = RAGService.response(
        "generation_unavailable", "Read the passages.", [{
            "citation_id": "S1", "reference": "Bala Kanda 1.1", "text": "Fixture passage"
        }]
    )
    result = BackendChatbot(service).answer_question("Who is Rama?", "ramayana")
    assert result["sources"]
    assert "Bala Kanda 1.1" in capsys.readouterr().out
    assert service.search_and_answer.call_args.args[1] == [
        "ramayana_verses_comprehensive", "ramayana_iyd_dataset", "ramayana_characters"
    ]


def test_setup_preserves_existing_environment(tmp_path, monkeypatch, capsys):
    import setup_local
    monkeypatch.setattr(Config, "BASE_DIR", tmp_path)
    (tmp_path / ".env").write_text("KEEP=example\n")
    monkeypatch.setattr("sys.argv", ["setup_local.py", "--create-env"])
    setup_local.main()
    assert (tmp_path / ".env").read_text() == "KEEP=example\n"


def test_source_filter_empty_string_remains_supported():
    service = Mock()
    service.search_and_answer.return_value = RAGService.response("no_results", "No passages.")
    client = create_app({"TESTING": True}, service).test_client()
    assert client.post("/api/search", json={"question": "Krishna", "source_filter": ""}).status_code == 200
