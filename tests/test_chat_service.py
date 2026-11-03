import pytest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
from app.main import app
from app.services.chat_service import get_piet_response, get_piet_chat_payload, remove_emojis, parse_piet_output
from fastapi.testclient import TestClient

client = TestClient(app)

def test_remove_emojis():
    """Valida que emojis são rigorosamente removidos dos diálogos."""
    text_with_emojis = "Hello! 😊 Let's talk about music 🎤🎶 and sports ⚽! How are you? 🤔"
    cleaned = remove_emojis(text_with_emojis)
    assert "😊" not in cleaned
    assert "🎤" not in cleaned
    assert "🎶" not in cleaned
    assert "⚽" not in cleaned
    assert "🤔" not in cleaned
    assert cleaned == "Hello! Let's talk about music and sports ! How are you?"

def test_parse_piet_output():
    """Valida a separação da fala em inglês da tradução em português."""
    raw = "I like pizza too! What toppings do you prefer? [PT: Eu gosto de pizza também! Quais coberturas você prefere?]"
    en, pt = parse_piet_output(raw)
    assert en == "I like pizza too! What toppings do you prefer?"
    assert pt == "Eu gosto de pizza também! Quais coberturas você prefere?"

@pytest.mark.asyncio
async def test_piet_response_structure():
    """Valida que o PIET responde em inglês, de forma concisa e com pergunta ao final."""
    session_id = "test-chat-session"
    user_msg = "I love traveling to mountains and hiking."
    
    reply = await get_piet_response(user_msg, history=[], session_id=session_id)
    assert len(reply.strip()) > 0
    # O professor deve fazer uma pergunta ao final conforme as regras pedagógicas
    assert "?" in reply, "PIET deve encerrar o turno com uma pergunta para estimular a conversa"
    assert remove_emojis(reply) == reply, "A resposta não deve conter emojis"

def test_chat_api_endpoint():
    """Valida o endpoint POST /api/chat retornando piet_response e translation."""
    response = client.post("/api/chat", json={
        "message": "I want to talk about my favorite foods.",
        "history": [],
        "session_id": "test-chat-api"
    })
    assert response.status_code == 200
    data = response.json()
    assert "piet_response" in data
    assert "translation" in data
    assert len(data["piet_response"].strip()) > 0
    assert remove_emojis(data["piet_response"]) == data["piet_response"]
