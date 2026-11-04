"""
Testes de API (integração) do PIET MVP com serviços MOCKADOS.

Exercitam todas as rotas REST sem depender de Ollama, Groq, Piper ou
Whisper reais — o mesmo contrato que o frontend consome é validado aqui.
"""
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import chat_service, help_service, memory_service

client = TestClient(app)


# ---------------------------------------------------------------------------
# /api/health e raiz
# ---------------------------------------------------------------------------
def test_health_contract():
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    # Contrato: status/servico/ambiente + provedor ativo em uso.
    # chat_provider foi adicionado quando o PIET migrou do Ollama 100% local
    # para provedores em nuvem (Ollama segue como fallback).
    assert body["status"] == "ok"
    assert body["service"] == "PIET MVP"
    assert body["environment"] == "local"
    assert body["chat_provider"] in {"groq", "ollama"}


def test_ollama_health_offline_is_graceful(monkeypatch):
    """Sem Ollama rodando, a rota deve responder 200 com ollama_online=False."""
    async def offline():
        return {"ollama_online": False, "error": "connection refused"}

    monkeypatch.setattr("app.main.check_ollama_health", offline)
    r = client.get("/api/ollama/health")
    assert r.status_code == 200
    assert r.json()["ollama_online"] is False


# ---------------------------------------------------------------------------
# /api/chat
# ---------------------------------------------------------------------------
def test_chat_returns_response_and_translation(monkeypatch):
    async def fake_payload(message, history, session_id):
        assert message == "I like dogs"  # emoji já removido pelo endpoint
        return {"piet_response": "Dogs are great! Which breed?", "translation": "Cães são ótimos! Qual raça?"}

    monkeypatch.setattr(chat_service, "get_piet_chat_payload", fake_payload)
    r = client.post("/api/chat", json={
        "message": "I like dogs 🐶",
        "history": [],
        "session_id": "api-chat-1",
    })
    assert r.status_code == 200
    body = r.json()
    assert set(body.keys()) == {"piet_response", "translation"}


def test_chat_first_message_saved_as_topic(monkeypatch):
    """RF01/RN01: a primeira mensagem da sessão vira tópico na memória."""
    async def fake_payload(message, history, session_id):
        return {"piet_response": "Nice! Tell me more.", "translation": "Legal!"}

    monkeypatch.setattr(chat_service, "get_piet_chat_payload", fake_payload)
    sid = "api-chat-topic"
    r = client.post("/api/chat", json={"message": "football and games", "history": [], "session_id": sid})
    assert r.status_code == 200
    assert "football and games" in memory_service.get_student_topics(sid)


def test_chat_does_not_duplicate_topic(monkeypatch):
    async def fake_payload(message, history, session_id):
        return {"piet_response": "Cool!", "translation": ""}

    monkeypatch.setattr(chat_service, "get_piet_chat_payload", fake_payload)
    sid = "api-chat-nodup"
    client.post("/api/chat", json={"message": "music", "history": [], "session_id": sid})
    client.post("/api/chat", json={"message": "second msg", "history": [], "session_id": sid})
    # Apenas o primeiro tópico é gravado
    assert memory_service.get_student_topics(sid) == ["music"]


def test_chat_long_message_not_saved_as_topic(monkeypatch):
    async def fake_payload(message, history, session_id):
        return {"piet_response": "Wow, long!", "translation": ""}

    monkeypatch.setattr(chat_service, "get_piet_chat_payload", fake_payload)
    sid = "api-chat-long"
    long_msg = "x" * 150
    client.post("/api/chat", json={"message": long_msg, "history": [], "session_id": sid})
    assert memory_service.get_student_topics(sid) == []


def test_chat_accepts_history_objects(monkeypatch):
    async def fake_payload(message, history, session_id):
        assert isinstance(history, list) and history[0]["role"] == "user"
        return {"piet_response": "Ok!", "translation": ""}

    monkeypatch.setattr(chat_service, "get_piet_chat_payload", fake_payload)
    r = client.post("/api/chat", json={
        "message": "hi",
        "history": [{"role": "user", "content": "hello"}],
        "session_id": "api-chat-hist",
    })
    assert r.status_code == 200


def test_chat_invalid_payload_rejected():
    r = client.post("/api/chat", json={"history": []})  # falta 'message'
    assert r.status_code == 422


# ---------------------------------------------------------------------------
# /api/help
# ---------------------------------------------------------------------------
def test_help_endpoint_contract(monkeypatch):
    async def fake_suggestions(last_message):
        return [
            {"en": "A", "pt": "a"},
            {"en": "B", "pt": "b"},
            {"en": "C", "pt": "c"},
        ]

    monkeypatch.setattr(help_service, "get_help_suggestions", fake_suggestions)
    r = client.post("/api/help", json={"last_piet_message": "What films do you like?"})
    assert r.status_code == 200
    assert len(r.json()["suggestions"]) == 3


def test_help_endpoint_500_on_unexpected_error(monkeypatch):
    async def boom(last_message):
        raise RuntimeError("unexpected")

    # get_help tem try/except -> HTTPException 500
    monkeypatch.setattr("app.api.help.get_help_suggestions", boom)
    r = client.post("/api/help", json={"last_piet_message": "hi"})
    assert r.status_code == 500


def test_help_requires_last_message():
    r = client.post("/api/help", json={})
    assert r.status_code == 422


# ---------------------------------------------------------------------------
# /api/memory/*
# ---------------------------------------------------------------------------
def test_memory_event_roundtrip():
    r = client.post("/api/memory/event", json={
        "session_id": "mem-api-1", "event_type": "topic", "content": "space travel"
    })
    assert r.status_code == 200
    assert r.json()["status"] == "success"
    event_id = r.json()["id"]
    assert event_id > 0

    r2 = client.get("/api/memory/events/mem-api-1")
    assert r2.status_code == 200
    data = r2.json()
    assert data["total_events"] == 1
    ev = data["events"][0]
    assert ev["id"] == event_id
    assert ev["event_type"] == "topic"
    assert "timestamp" in ev


def test_memory_events_empty_session():
    r = client.get("/api/memory/events/no-such-session")
    assert r.status_code == 200
    assert r.json()["total_events"] == 0


def test_memory_summary_endpoint():
    client.post("/api/memory/event", json={
        "session_id": "mem-api-2", "event_type": "difficulty", "content": "articles the/a"
    })
    r = client.get("/api/memory/summary/mem-api-2")
    assert r.status_code == 200
    assert "articles the/a" in r.json()["summary"]


def test_memory_autonomy_endpoint():
    sid = "mem-api-3"
    client.post("/api/memory/event", json={"session_id": sid, "event_type": "help_requested", "content": "q"})
    r = client.get(f"/api/memory/autonomy/{sid}")
    assert r.status_code == 200
    body = r.json()
    for key in ("autonomy_score", "autonomy_level", "total_events", "help_requests"):
        assert key in body


def test_memory_topics_endpoint():
    sid = "mem-api-4"
    client.post("/api/memory/event", json={"session_id": sid, "event_type": "topic", "content": "judo"})
    client.post("/api/memory/event", json={"session_id": sid, "event_type": "topic", "content": "sushi"})
    r = client.get(f"/api/memory/topics/{sid}")
    assert r.status_code == 200
    assert set(r.json()["topics"]) == {"judo", "sushi"}


def test_memory_event_invalid_body():
    r = client.post("/api/memory/event", json={"session_id": "x"})
    assert r.status_code == 422
