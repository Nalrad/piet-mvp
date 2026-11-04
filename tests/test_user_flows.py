"""
TESTES DE USUÁRIO (extensão da UC01–UC05 do Blueprint PIET).

Simulam fluxos completos do ponto de vista do aluno iniciante de inglês:
  UC01 - Abertura de conversa com tema livre (RN01/RF01)
  UC02 - Aluno trava -> pede ajuda e usa sugestão (RF06-RF08, RN05/RN06)
  UC03 - Silêncio -> "estou pensando" -> expiração -> apoio automático (RN03/RN04)
  UC04 - Consulta do perfil evolutivo / autonomia (Seção 07)
  UC05 - Interface web entregue ao usuário (HTML + contratos JS<->API)

Os LLMs são mockados para garantir determinismo; as regras de negócio e o
contrato entre frontend e backend são validados de ponta a ponta.
"""
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import chat_service, help_service
from app.services.memory_service import (
    save_event,
    get_autonomy_stats,
    get_pedagogical_summary,
    get_student_topics,
)

client = TestClient(app)
STATIC_INDEX = Path(__file__).resolve().parent.parent / "backend" / "static" / "index.html"


def mock_groq_reply(monkeypatch, reply_en, reply_pt):
    """Simula o professor PIET devolvendo resposta fixa (en+pt)."""
    async def fake(message, history=None, session_id="default-session"):
        return {"piet_response": reply_en, "translation": reply_pt}

    # O endpoint importa get_piet_chat_payload no namespace de app.main;
    # patch nos dois locais para isolar totalmente a chamada externa.
    monkeypatch.setattr(chat_service, "get_piet_chat_payload", fake)
    monkeypatch.setattr("app.main.get_piet_chat_payload", fake)


# =========================================================================
# UC01 — Aluno inicia conversa sobre tema livre (RN01)
# =========================================================================
def test_uc01_student_opens_free_topic_flow(monkeypatch):
    """João entra no site, escolhe falar de videogames e o PIET registra o tema."""
    sid = "uc01-joao"
    mock_groq_reply(
        monkeypatch,
        "Video games are fun! What is your favorite game?",
        "Videogames são divertidos! Qual é o seu jogo favorito?",
    )

    # 1. Página inicial carrega com a interface de chat
    page = client.get("/")
    assert page.status_code == 200
    assert 'id="chat-box"' in page.text

    # 2. João envia a primeira mensagem (tema livre, sem currículo imposto)
    r = client.post("/api/chat", json={
        "message": "I want to talk about video games",
        "history": [],
        "session_id": sid,
    })
    assert r.status_code == 200
    body = r.json()

    # 3. PIET responde em inglês, curto, com pergunta e tradução indissociável (RF10)
    assert "?" in body["piet_response"]
    assert len(body["piet_response"].split(".")) <= 4  # máx. ~2 frases
    assert body["translation"]  # tradução sempre presente junto da fala

    # 4. O tema escolhido pelo aluno fica registrado na memória pedagógica
    assert "I want to talk about video games" in get_student_topics(sid)


def test_uc01_student_writes_in_portuguese_gets_translation_prompt():
    """Maria escreve em português; o prompt do sistema exige padrão de tradução (regra 7)."""
    from app.services.chat_service import BASE_SYSTEM_PROMPT

    assert "If the user writes in Portuguese" in BASE_SYSTEM_PROMPT
    assert "Can you try saying that?" in BASE_SYSTEM_PROMPT


# =========================================================================
# UC02 — Aluno trava e usa o andaime pedagógico (RF06–RF08, RN05/RN06)
# =========================================================================
def test_uc02_student_uses_help_scaffold_end_to_end(monkeypatch):
    sid = "uc02-maria"

    # Passo 1: conversa normal — PIET faz uma pergunta
    mock_groq_reply(
        monkeypatch,
        "Nice! Do you play every day?",
        "Legal! Você joga todo dia?",
    )
    client.post("/api/chat", json={
        "message": "I play soccer", "history": [], "session_id": sid,
    })

    # Passo 2: Maria trava e pede ajuda (evento help_requested como no frontend)
    save_event(sid, "help_requested", "Nice! Do you play every day?")

    # Passo 3: backend devolve exatamente 3 sugestões com en+pt (mock do Ollama)
    async def fake_help(last_message):
        assert last_message == "Nice! Do you play every day?"
        return [
            {"en": "Yes, I play every day.", "pt": "Sim, eu jogo todo dia."},
            {"en": "Only on weekends.", "pt": "Somente nos fins de semana."},
            {"en": "I am not sure.", "pt": "Não tenho certeza."},
        ]

    monkeypatch.setattr("app.api.help.get_help_suggestions", fake_help)
    r = client.post("/api/help", json={"last_piet_message": "Nice! Do you play every day?"})
    assert r.status_code == 200
    suggestions = r.json()["suggestions"]
    assert len(suggestions) == 3                      # RN05
    assert all(s["en"] and s["pt"] for s in suggestions)  # RN06

    # Passo 4: Maria escolhe uma sugestão -> vira mensagem dela e fica na memória
    chosen = suggestions[1]["en"]
    save_event(sid, "help_chosen", chosen)
    r2 = client.post("/api/chat", json={
        "message": chosen, "history": [{"role": "user", "content": chosen}],
        "session_id": sid,
    })
    assert r2.status_code == 200
    summary = get_pedagogical_summary(sid)
    assert "Padrões de ajuda" in summary
    assert chosen in summary


# =========================================================================
# UC03 — Ciclo de silêncio/intervenção (RN03: 5s, RN04: +10s)
# =========================================================================
def test_uc03_silence_and_thinking_events_feed_intervention():
    """O frontend registra os eventos de timing; o backend precisa aceitá-los."""
    sid = "uc03-pedro"

    for payload in (
        {"session_id": sid, "event_type": "silence_detected", "content": "5s inatividade do aluno"},
        {"session_id": sid, "event_type": "silence_thinking", "content": "Aluno pediu 10s para formular pensamento"},
    ):
        r = client.post("/api/memory/event", json=payload)
        assert r.status_code == 200

    stats = get_autonomy_stats(sid)
    assert stats["total_events"] == 2


def test_uc03_timing_rules_are_configurable_via_settings():
    """RN03/RN04 calibrados (10s/15s): o frontend consome /api/config dinamicamente."""
    from app.config import settings

    assert settings.silence_timeout_seconds == 10
    assert settings.thinking_extension_seconds == 15

    html = STATIC_INDEX.read_text(encoding="utf-8")
    # Sem timeouts hardcoded: timers usam as variáveis vindas de /api/config
    assert "}, timingConfig.silence_timeout_ms);" in html
    assert "}, timingConfig.thinking_extension_ms);" in html
    assert "}, 5000);" not in html and "}, 10000);" not in html
    # Defaults de boot batem com o config do backend
    assert f"silence_timeout_ms: {settings.silence_timeout_seconds * 1000}" in html
    assert f"thinking_extension_ms: {settings.thinking_extension_seconds * 1000}" in html


def test_uc03_api_config_exposes_calibrated_timings():
    """GET /api/config devolve 10000ms/15000ms e as temperaturas calibradas."""
    cfg = client.get("/api/config").json()
    assert cfg["silence_timeout_ms"] == 10000
    assert cfg["thinking_extension_ms"] == 15000
    assert cfg["chat_temperature"] > 0.5
    assert cfg["help_temperature"] <= 0.5


# =========================================================================
# UC04 — Professor/aluno consulta o perfil evolutivo (Seção 07)
# =========================================================================
def test_uc04_memory_modal_data_contract():
    """O modal 'Memória Pedagógica' consome autonomy + summary; valida o contrato."""
    sid = "uc04-ana"
    save_event(sid, "topic", "k-pop music")
    save_event(sid, "help_requested", "What do you listen to?")
    save_event(sid, "help_chosen", "I don't know how to say it.")

    autonomy = client.get(f"/api/memory/autonomy/{sid}").json()
    summary = client.get(f"/api/memory/summary/{sid}").json()

    # Campos exibidos no modal
    for key in ("autonomy_level", "autonomy_score", "total_events", "help_requests"):
        assert key in autonomy
    assert "summary" in summary

    # Conteúdo pedagógico real
    assert "k-pop music" in summary["summary"]
    assert autonomy["help_requests"] == 2
    # Padrão "don't know how to say it" deve disparar recomendação de adaptação
    assert "ADAPTAÇÃO RECOMENDADA" in summary["summary"]


# =========================================================================
# UC05 — Interface do usuário (HTML/JS) e contratos com o backend
# =========================================================================
@pytest.fixture(scope="module")
def index_html():
    return STATIC_INDEX.read_text(encoding="utf-8")


def test_uc05_page_has_required_ui_elements(index_html):
    """Elementos essenciais da jornada do aluno existem na página."""
    for element in (
        'id="chat-box"', 'id="intervention-menu"', 'id="user-input"',
        'class="send-btn"', 'id="mic-btn"', 'id="memory-modal"',
    ):
        assert element in index_html, f"Falta elemento de UI: {element}"


def test_uc05_initial_greeting_is_bilingual_and_emoji_free(index_html):
    """RF01/RF10: abertura com fala em inglês + tradução PT, sem emojis."""
    m_en = re.search(r"greetingEnglish = '([^']+)'", index_html)
    m_pt = re.search(r"greetingPortuguese = '([^']+)'", index_html)
    assert m_en and m_pt
    assert m_en.group(1).endswith("?")          # abre com pergunta (regra pedagógica)
    assert "Sobre o que você gostaria" in m_pt.group(1)
    assert not re.search(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", m_en.group(1))


def test_uc05_frontend_calls_only_existing_backend_routes(index_html):
    """Todo fetch() do JS deve apontar para rota registrada na aplicação."""
    routes = {getattr(r, "path", None) for r in app.routes}
    fetched = set(re.findall(r"fetch\(['\"`]/([^'\"]+?)['\"`]?[,)]", index_html))
    called_paths = {"/" + f.split("?")[0] for f in fetched}
    # Normaliza templates `/api/memory/autonomy/${sessionId}` -> prefixo da rota
    for path in called_paths:
        if path in routes:
            continue
        assert any(
            path.startswith(rp.split("{")[0]) for rp in routes if rp
        ), f"Frontend chama rota inexistente: {path}"


def test_uc05_session_id_is_persistent_for_the_user(index_html):
    """O aluno mantém identidade entre visitas (localStorage), essencial à memória."""
    assert "localStorage.getItem('piet_session_id')" in index_html
    assert "localStorage.setItem('piet_session_id'" in index_html


def test_uc05_sanitizer_blocks_emojis_in_rendering(index_html):
    """Regra transversal: zero emojis na interface do aluno."""
    assert "function sanitizeNoEmojis" in index_html
    # addMessage sanitiza antes de renderizar
    m = re.search(r"function addMessage\(.*?\n        \}", index_html, flags=re.DOTALL)
    assert m and "sanitizeNoEmojis(text)" in m.group(0)


def test_uc05_help_buttons_expose_three_actions(index_html):
    """Menu de intervenção oferece pensar (+15s) e ajuda, conforme RF04.

    Calibração nov/2026: ciclo de silêncio = 10s; extensão "Estou pensando"
    = 15s. O rótulo do botão é dinâmico (lido de /api/config), por isso o
    HTML traz apenas o valor default +15s — a coerência backend/frontend é
    coberta em test_uc03_* acima.
    """
    assert "handleThinking()" in index_html
    assert "handleHelp()" in index_html
    assert "Estou pensando (+" in index_html  # rotulo dinamico via JS
    assert "thinking_extension_ms: 15000" in index_html
    assert "Preciso de ajuda" in index_html
