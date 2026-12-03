"""
Testes UNITÁRIOS do help_service (RN05/RN06) com Ollama mockado.

Cobrem os caminhos de parsing robusto do JSON retornado pelo modelo local,
o preenchimento até 3 sugestões (fallback pool) e a degradação graciosa.
"""
import json

import pytest

from app.services import help_service
from app.services.help_service import get_help_suggestions


class _FakeResponse:
    def __init__(self, content, status=200):
        self._content = content
        self.status_code = status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return {"message": {"content": self._content}}


class _FakeAsyncClient:
    last_json = None

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def post(self, url, json=None):
        _FakeAsyncClient.last_json = json
        return self.response


def install_ollama_mock(monkeypatch, content, status=200):
    cls = type("M", (_FakeAsyncClient,), {"response": _FakeResponse(content, status)})
    monkeypatch.setattr(help_service.httpx, "AsyncClient", cls)


SUGGESTIONS_JSON = json.dumps({
    "suggestions": [
        {"en": "I like action movies.", "pt": "Eu gosto de filmes de ação."},
        {"en": "I prefer comedies.", "pt": "Eu prefiro comédias."},
        {"en": "I watch at home.", "pt": "Eu assisto em casa."},
    ]
})


async def test_valid_json_returns_three_suggestions(monkeypatch):
    install_ollama_mock(monkeypatch, SUGGESTIONS_JSON)
    result = await get_help_suggestions("What movies do you like?")
    assert len(result) == 3  # RN05
    assert result[0]["en"] == "I like action movies."
    for item in result:  # RN06
        assert item["en"].strip() and item["pt"].strip()


async def test_markdown_fenced_json_is_cleaned(monkeypatch):
    install_ollama_mock(monkeypatch, f"```json\n{SUGGESTIONS_JSON}\n```")
    result = await get_help_suggestions("What movies do you like?")
    assert len(result) == 3


async def test_bare_list_response_is_accepted(monkeypatch):
    install_ollama_mock(monkeypatch, json.dumps(json.loads(SUGGESTIONS_JSON)["suggestions"]))
    result = await get_help_suggestions("Tell me about your day.")
    assert len(result) == 3


async def test_alternative_key_responses(monkeypatch):
    install_ollama_mock(
        monkeypatch,
        json.dumps({"responses": json.loads(SUGGESTIONS_JSON)["suggestions"]}),
    )
    result = await get_help_suggestions("Where are you from?")
    assert len(result) == 3


async def test_single_object_response_is_accepted(monkeypatch):
    install_ollama_mock(
        monkeypatch,
        json.dumps({"en": "I am fine.", "pt": "Eu estou bem."}),
    )
    result = await get_help_suggestions("How are you?")
    # 1 gerada + 2 do fallback pool = 3 (RN05 garantida)
    assert len(result) == 3
    assert result[0] == {"en": "I am fine.", "pt": "Eu estou bem."}


async def test_partial_results_are_completed_with_fallback(monkeypatch):
    two = json.dumps({"suggestions": json.loads(SUGGESTIONS_JSON)["suggestions"][:2]})
    install_ollama_mock(monkeypatch, two)
    result = await get_help_suggestions("What did you eat?")
    assert len(result) == 3
    # fallback não duplica frases já presentes
    ens = [s["en"].lower() for s in result]
    assert len(set(ens)) == 3


async def test_invalid_items_are_filtered(monkeypatch):
    install_ollama_mock(monkeypatch, json.dumps({
        "suggestions": [
            {"en": "Valid one.", "pt": "Válida."},
            {"en": "   ", "pt": "vazia"},          # vazia -> descartada
            {"en": "sem pt"},                       # sem tradução -> descartada
            "not-a-dict",                           # formato errado -> descartada
            {"en": "Valid two.", "pt": "Válida 2."},
        ]
    }))
    result = await get_help_suggestions("Any plans?")
    assert len(result) == 3
    assert {"en": "Valid one.", "pt": "Válida."} in result
    assert {"en": "Valid two.", "pt": "Válida 2."} in result


async def test_garbage_output_falls_back_to_pool(monkeypatch):
    install_ollama_mock(monkeypatch, "this is not json at all {{{")
    result = await get_help_suggestions("What is your hobby?")
    assert len(result) == 3
    assert all("en" in s and "pt" in s for s in result)


async def test_http_error_falls_back_to_pool(monkeypatch):
    install_ollama_mock(monkeypatch, "", status=500)
    result = await get_help_suggestions("What is your hobby?")
    assert len(result) == 3


async def test_request_uses_json_format_and_model(monkeypatch):
    """RN05 exige saída estruturada: o serviço deve pedir JSON ao Ollama."""
    install_ollama_mock(monkeypatch, SUGGESTIONS_JSON)
    await get_help_suggestions("Cool! And you?")
    body = _FakeAsyncClient.last_json
    assert body["format"] == "json"
    assert body["stream"] is False
    assert "model" in body
    # A última mensagem do prompt deve conter a pergunta do PIET
    assert "Cool! And you?" in body["messages"][-1]["content"]
