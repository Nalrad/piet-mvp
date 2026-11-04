"""
Testes UNITÁRIOS do chat_service (nível 1 da pirâmide de testes).

Todos os testes usam mock do Groq (httpx.AsyncClient), portanto NÃO dependem
de rede, chave de API ou LLM real — são determinísticos e rápidos.
O script de produção NÃO foi alterado; apenas seu comportamento é exercitado.
"""
import json

import pytest

from app.services import chat_service
from app.services.chat_service import (
    remove_emojis,
    parse_piet_output,
    get_piet_chat_payload,
    get_piet_response,
)


# ---------------------------------------------------------------------------
# Helpers de mock
# ---------------------------------------------------------------------------
class _FakeResponse:
    def __init__(self, payload, status=200, raise_on_status=False):
        self._payload = payload
        self.status_code = status
        self._raise = raise_on_status

    def raise_for_status(self):
        if self._raise:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._payload


class _FakeAsyncClient:
    """Substitui httpx.AsyncClient capturando a requisição enviada ao Groq."""

    last_kwargs = None

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def post(self, url, **kwargs):
        _FakeAsyncClient.last_kwargs = {"url": url, **kwargs}
        return self.response


def install_groq_mock(monkeypatch, raw_content=None, error=False):
    payload = {
        "choices": [{"message": {"content": raw_content or ""}}]
    }
    cls = type("M", (_FakeAsyncClient,), {
        "response": _FakeResponse(payload, raise_on_status=error)
    })
    monkeypatch.setattr(chat_service.httpx, "AsyncClient", cls)
    return cls


# ---------------------------------------------------------------------------
# remove_emojis
# ---------------------------------------------------------------------------
def test_remove_emojis_basic():
    assert remove_emojis("Hello 😊 world") == "Hello world"


def test_remove_emojis_flag_and_symbols():
    # Bandeiras (região U+1F1E6–U+1F1FF caem dentro do range \U00010000+)
    assert remove_emojis("I am 🇺🇸 proud") == "I am proud"


@pytest.mark.parametrize(
    "text",
    ["", "   ", "Plain ascii text.", "Acentuação português çãõ"],
)
def test_remove_emojis_preserves_plain_text(text):
    assert remove_emojis(text) == text.strip()


def test_remove_emojis_collapses_spaces():
    assert remove_emojis("Hi 😃   there 🎉") == "Hi there"


# ---------------------------------------------------------------------------
# parse_piet_output
# ---------------------------------------------------------------------------
def test_parse_output_with_translation():
    en, pt = parse_piet_output(
        "Nice! What food do you like? [PT: Legal! Que comida você gosta?]"
    )
    assert en == "Nice! What food do you like?"
    assert pt == "Legal! Que comida você gosta?"


def test_parse_output_without_marker():
    en, pt = parse_piet_output("Just english text here.")
    assert en == "Just english text here."
    assert pt == ""


def test_parse_output_multiline_marker():
    en, pt = parse_piet_output("Line one.\n[PT: Tradução\nem duas linhas.]")
    assert en == "Line one."
    assert pt == "Tradução em duas linhas."


def test_parse_output_strips_emojis():
    en, pt = parse_piet_output("Great! 😄 [PT: Ótimo!]")
    assert "😄" not in en
    assert pt == "Ótimo!"


# ---------------------------------------------------------------------------
# get_piet_chat_payload (com Groq mockado)
# ---------------------------------------------------------------------------
async def test_payload_parses_en_and_pt(monkeypatch):
    install_groq_mock(
        monkeypatch,
        raw_content="Pizza is great! Do you cook? [PT: Pizza é ótima! Você cozinha?]",
    )
    result = await get_piet_chat_payload("I love pizza", [], "s1")
    assert result["piet_response"] == "Pizza is great! Do you cook?"
    assert result["translation"] == "Pizza é ótima! Você cozinha?"


async def test_payload_fallback_when_model_returns_empty(monkeypatch):
    install_groq_mock(monkeypatch, raw_content="   ")
    result = await get_piet_chat_payload("hello", [], "s2")
    assert result["piet_response"] == (
        "I'm sorry, I didn't catch that. Could you please repeat?"
    )


async def test_payload_error_is_graceful(monkeypatch):
    install_groq_mock(monkeypatch, error=True)
    result = await get_piet_chat_payload("hello", [], "s3")
    assert result["piet_response"].startswith("Error connecting to PIET Cloud:")
    assert result["translation"] == ""


async def test_payload_dedupes_current_message_in_history(monkeypatch):
    """Frontend envia a mensagem atual DENTRO do history; o serviço deve removê-la."""
    install_groq_mock(monkeypatch, raw_content="Ok! And you? [PT: Ok! E você?]")
    msg = "I like movies"
    history = [
        {"role": "user", "content": msg},
    ]
    await get_piet_chat_payload(msg, history, "s4")
    sent = _FakeAsyncClient.last_kwargs["json"]["messages"]
    user_msgs = [m for m in sent if m["role"] == "user"]
    assert len(user_msgs) == 1, "mensagem duplicada não deveria ser reenviada"


async def test_payload_trims_history_to_last_six(monkeypatch):
    install_groq_mock(monkeypatch, raw_content="Cool! Why? [PT: Legal! Por quê?]")
    history = [
        {"role": "user" if i % 2 == 0 else "assistant", "content": f"turn {i}"}
        for i in range(12)
    ]
    await get_piet_chat_payload("new message", history, "s5")
    sent = _FakeAsyncClient.last_kwargs["json"]["messages"]
    # system + 6 mensagens recentes + mensagem atual = 8
    assert len(sent) == 8
    assert sent[0]["role"] == "system"


async def test_payload_injects_memory_context(monkeypatch):
    from app.services.memory_service import save_event

    save_event("s6", "topic", "astronomy and planets")
    install_groq_mock(monkeypatch, raw_content="Space is fun! What star? [PT: O espaço é legal! Qual estrela?]")
    await get_piet_chat_payload("hi", [], "s6")
    system_prompt = _FakeAsyncClient.last_kwargs["json"]["messages"][0]["content"]
    assert "STUDENT CONTEXT" in system_prompt
    assert "astronomy and planets" in system_prompt


async def test_payload_strips_emojis_from_user_message(monkeypatch):
    install_groq_mock(monkeypatch, raw_content="Nice! [PT: Legal!]")
    await get_piet_chat_payload("I ❤️ music 🎵", [], "s7")
    sent = _FakeAsyncClient.last_kwargs["json"]["messages"]
    user_content = sent[-1]["content"]
    assert "❤️" not in user_content and "🎵" not in user_content


async def test_get_piet_response_returns_only_english(monkeypatch):
    install_groq_mock(monkeypatch, raw_content="Hello there! How are you? [PT: Olá! Como você está?]")
    reply = await get_piet_response("hi", [], "s8")
    assert reply == "Hello there! How are you?"


async def test_payload_request_shape(monkeypatch):
    """Valida parâmetros enviados ao Groq (modelo, temperatura, penalties)."""
    install_groq_mock(monkeypatch, raw_content="Hi! [PT: Oi!]")
    await get_piet_chat_payload("hello", [], "s9")
    kwargs = _FakeAsyncClient.last_kwargs
    body = kwargs["json"]
    assert kwargs["url"].endswith("/chat/completions")
    assert body["model"]
    assert body["temperature"] == 0.7
    assert body["max_tokens"] == 150
    assert "Authorization" in kwargs["headers"]
