"""
Testes UNITÁRIOS do memory_service e ollama_service com dependências mockadas.

Cobrem: gravação/leitura de eventos, resumo pedagógico com adaptações
recomendadas (RN07/RN08 implícitas no Blueprint) e o cálculo do score de
autonomia (Seção 07), além da verificação de saúde do Ollama online/offline.
"""
import pytest

from app.services import ollama_service
from app.services.memory_service import (
    save_event,
    get_pedagogical_summary,
    get_student_topics,
    get_autonomy_stats,
)


# =========================================================================
# MEMORY SERVICE (banco em memória via conftest)
# =========================================================================
def test_save_event_returns_persisted_object():
    ev = save_event("m1", "topic", "football")
    assert ev is not None and ev.id > 0
    assert ev.session_id == "m1" and ev.event_type == "topic"


def test_events_are_isolated_per_session():
    save_event("sessionA", "topic", "music")
    save_event("sessionB", "topic", "cooking")
    assert get_student_topics("sessionA") == ["music"]
    assert get_student_topics("sessionB") == ["cooking"]
    assert get_student_topics("unknown-session") == []


def test_summary_for_new_student():
    summary = get_pedagogical_summary("brand-new-session")
    assert "aluno novo" in summary.lower()


def test_summary_without_pedagogical_detail():
    save_event("m2", "silence_thinking", "10s")
    summary = get_pedagogical_summary("m2")
    assert "sem detalhes pedagógicos" in summary


def test_summary_difficulty_and_help_patterns():
    save_event("m3", "difficulty", "past tense")
    save_event("m3", "help_chosen", "I don't know how to say it.")
    save_event("m3", "help_chosen", "I don't know how to say it.")
    summary = get_pedagogical_summary("m3")
    assert "past tense" in summary
    assert "Padrões de ajuda" in summary
    assert "2 vez(es)" in summary
    # Recomendação de adaptação disparada pelo padrão mais frequente
    assert "ADAPTAÇÃO RECOMENDADA" in summary
    assert "extremamente sucinto" in summary


def test_summary_repeat_question_adaptation():
    save_event("m4", "help_chosen", "Can you repeat the question?")
    summary = get_pedagogical_summary("m4")
    assert "vocabulário muito simples" in summary


def test_summary_respects_limit_parameter():
    for i in range(15):
        save_event("m5", "topic", f"topic {i}")
    topics_limited = get_pedagogical_summary("m5", limit=5)
    # Apenas os 5 primeiros eventos entram no resumo
    assert "topic 5" not in topics_limited


# --------- Autonomia (Blueprint Seção 07) ---------
def test_autonomy_empty_session_scores_100():
    stats = get_autonomy_stats("never-used-session")
    assert stats["autonomy_score"] == 100
    assert stats["autonomy_level"] == "Iniciando"
    assert stats["total_events"] == 0


def test_autonomy_full_independence():
    session = "auto-high"
    save_event(session, "topic", "travel")
    save_event(session, "difficulty", "articles")
    stats = get_autonomy_stats(session)
    assert stats["autonomy_score"] == 100
    assert stats["autonomy_level"] == "Alta Autonomia"


def test_autonomy_medium_level():
    session = "auto-mid"
    # 6 eventos, 3 de ajuda -> 100 - 50 = 50 => Média Autonomia
    save_event(session, "topic", "games")
    save_event(session, "help_requested", "q1")
    save_event(session, "help_chosen", "a1")
    save_event(session, "help_requested", "q2")
    save_event(session, "topic", "films")
    save_event(session, "difficulty", "phrasal verbs")
    stats = get_autonomy_stats(session)
    assert stats["help_requests"] == 3
    assert stats["autonomy_score"] == 50
    assert stats["autonomy_level"] == "Média Autonomia"


def test_autonomy_silence_counts_half_weight():
    session = "auto-sil"
    # 4 eventos: 2 silêncios * 0.5 = 1.0 suporte / 4 => 25% => 75 pontos
    save_event(session, "silence_thinking", "t1")
    save_event(session, "silence_timeout", "t2")
    save_event(session, "topic", "books")
    save_event(session, "topic", "space")
    stats = get_autonomy_stats(session)
    assert stats["silence_interventions"] == 2
    assert stats["autonomy_score"] == 75


def test_autonomy_low_level_with_scaffolding_flag():
    session = "auto-low"
    save_event(session, "help_requested", "q")
    save_event(session, "help_chosen", "a")
    save_event(session, "help_requested", "q2")
    stats = get_autonomy_stats(session)
    assert stats["autonomy_score"] < 50
    assert stats["autonomy_level"] == "Necessita Andaime Pedagógico"


# =========================================================================
# OLLAMA SERVICE (httpx mockado)
# =========================================================================
class _FakeResponse:
    def __init__(self, payload, status=200):
        self._payload = payload
        self.status_code = status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._payload


class _FakeAsyncClient:
    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def get(self, url, timeout=None):
        return self.response


def install_tags_mock(monkeypatch, payload, status=200):
    cls = type("M", (_FakeAsyncClient,), {"response": _FakeResponse(payload, status)})
    monkeypatch.setattr(ollama_service.httpx, "AsyncClient", cls)


async def test_ollama_health_online_with_model(monkeypatch):
    install_tags_mock(monkeypatch, {"models": [{"name": "gemma2:2b"}, {"name": "llama3"}]})
    data = await ollama_service.check_ollama_health()
    assert data["ollama_online"] is True
    assert data["model_available"] is True
    assert "gemma2:2b" in data["available_models"]


async def test_ollama_health_online_model_missing(monkeypatch):
    install_tags_mock(monkeypatch, {"models": [{"name": "mistral"}]})
    data = await ollama_service.check_ollama_health()
    assert data["ollama_online"] is True
    assert data["model_available"] is False


async def test_ollama_health_offline(monkeypatch):
    class _Boom(_FakeAsyncClient):
        async def get(self, url, timeout=None):
            raise ConnectionError("connection refused")

    monkeypatch.setattr(ollama_service.httpx, "AsyncClient", _Boom)
    data = await ollama_service.check_ollama_health()
    assert data["ollama_online"] is False
    assert "error" in data
