import pytest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
from app.main import app
from app.services.audio_service import synthesize_speech, transcribe_audio, get_piper_cmd
from fastapi.testclient import TestClient

client = TestClient(app)

def test_piper_cmd_resolution():
    """Valida que o comando do Piper TTS é resolvido sem conflitos com o sistema."""
    cmd = get_piper_cmd()
    assert cmd != "/usr/bin/piper", "Não deve apontar para o utilitário GNOME piper"
    assert Path(cmd).exists() or cmd == "piper"

@pytest.mark.asyncio
async def test_synthesize_and_transcribe_audio():
    """Valida o pipeline completo de áudio local: Síntese TTS e Transcrição STT."""
    test_phrase = "Good morning, how are you today?"
    
    # 1. TTS
    audio_path = await synthesize_speech(test_phrase)
    assert Path(audio_path).exists()
    assert Path(audio_path).stat().st_size > 1000, "Arquivo de áudio deve conter dados de voz"
    
    # 2. STT
    with open(audio_path, "rb") as f:
        audio_bytes = f.read()
    
    transcribed = await transcribe_audio(audio_bytes, suffix=".wav")
    assert len(transcribed.strip()) > 0
    # Valida palavras-chave presentes no texto original
    assert any(w in transcribed.lower() for w in ["good", "morning", "how", "are", "you", "today"])

def test_tts_api_endpoint():
    """Valida o endpoint POST /api/tts."""
    response = client.post("/api/tts", json={"text": "Hello PIET!"})
    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/wav"
    assert len(response.content) > 1000

def test_stt_api_endpoint(tmp_path):
    """Valida o endpoint POST /api/stt enviando arquivo de áudio."""
    import asyncio
    audio_path = asyncio.run(synthesize_speech("Testing voice recognition."))
    
    with open(audio_path, "rb") as f:
        response = client.post("/api/stt", files={"file": ("test.wav", f, "audio/wav")})
    
    assert response.status_code == 200
    data = response.json()
    assert "text" in data
    assert len(data["text"]) > 0
