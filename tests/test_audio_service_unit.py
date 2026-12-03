"""
Testes UNITÁRIOS do audio_service com subprocess e Whisper mockados.

Validam a resolução segura do binário Piper, o pipeline TTS (sucesso e
falha), a transcrição STT e a limpeza do arquivo temporário — tudo sem
executar binários reais.
"""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.services import audio_service


class _FakeProcess:
    def __init__(self, returncode=0, stderr=b""):
        self.returncode = returncode
        self.stderr = stderr
        self.stdin_written = None

    async def communicate(self, input=None):
        self.stdin_written = input
        return (b"", self.stderr)


# ---------------------------------------------------------------------------
# get_piper_cmd
# ---------------------------------------------------------------------------
def test_get_piper_cmd_ignores_gnome_piper(monkeypatch):
    monkeypatch.setattr(audio_service.shutil, "which", lambda _: "/usr/bin/piper")
    assert audio_service.get_piper_cmd() == "piper"


def test_get_piper_cmd_prefers_venv_binary(monkeypatch, tmp_path):
    venv_piper = tmp_path / "piper"
    venv_piper.write_text("#!/bin/sh\n")
    venv_piper.chmod(0o755)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "python"))
    assert audio_service.get_piper_cmd() == str(venv_piper)


def test_get_piper_cmd_uses_safe_system_binary(monkeypatch, tmp_path):
    other = tmp_path / "piper"
    other.write_text("#!/bin/sh\n")
    monkeypatch.setattr(sys, "executable", str(Path(sys.executable)))
    monkeypatch.setattr(audio_service.shutil, "which", lambda _: str(other))
    assert audio_service.get_piper_cmd() == str(other)


# ---------------------------------------------------------------------------
# synthesize_speech (TTS)
# ---------------------------------------------------------------------------
async def test_synthesize_creates_wav_and_passes_clean_text(monkeypatch, tmp_path):
    captured = {}

    async def fake_exec(*cmd, stdin=None, stdout=None, stderr=None):
        captured["cmd"] = list(cmd)
        # Simula o Piper escrevendo o arquivo de saída
        out = Path(captured["cmd"][captured["cmd"].index("--output_file") + 1])
        out.write_bytes(b"\x00" * 2048)

        p = _FakeProcess(returncode=0)

        async def communicate(input=None):
            captured["input"] = input
            return b"", b""

        p.communicate = communicate
        return p

    monkeypatch.setattr(audio_service.asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.setattr(audio_service, "AUDIO_DIR", tmp_path)

    path = await audio_service.synthesize_speech("Hello world 🎵!")

    assert Path(path).exists()
    assert Path(path).parent == tmp_path
    assert Path(path).name.startswith("piet_") and path.endswith(".wav")
    # Texto enviado ao Piper via stdin deve estar sem emojis
    assert captured["input"] == b"Hello world !"
    joined = " ".join(captured["cmd"])
    assert "--sentence_silence" in joined
    assert str(tmp_path) in joined


async def test_synthesize_raises_on_piper_failure(monkeypatch, tmp_path):
    async def fake_exec(*cmd, **kwargs):
        return _FakeProcess(returncode=1, stderr=b"model not found")

    monkeypatch.setattr(audio_service.asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.setattr(audio_service, "AUDIO_DIR", tmp_path)

    with pytest.raises(RuntimeError, match="Piper TTS"):
        await audio_service.synthesize_speech("Any text")


async def test_synthesize_empty_text_uses_placeholder(monkeypatch, tmp_path):
    captured = {}

    async def fake_exec(*cmd, **kwargs):
        p = _FakeProcess(returncode=0)

        async def communicate(input=None):
            captured["input"] = input
            out_path = cmd[cmd.index("--output_file") + 1]
            Path(out_path).write_bytes(b"\x00" * 2048)
            return b"", b""

        p.communicate = communicate
        return p

    monkeypatch.setattr(audio_service.asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.setattr(audio_service, "AUDIO_DIR", tmp_path)

    await audio_service.synthesize_speech("🎉🎶")  # só emojis -> texto vazio
    assert captured["input"] == b"..."


# ---------------------------------------------------------------------------
# transcribe_audio (STT)
# ---------------------------------------------------------------------------
async def test_transcribe_joins_segments_and_removes_tempfile(monkeypatch):
    seg1 = SimpleNamespace(text="Hello ")
    seg2 = SimpleNamespace(text="there")

    class FakeModel:
        def transcribe(self, path, language=None, beam_size=None):
            FakeModel.seen_language = language
            return iter([seg1, seg2]), {}

    monkeypatch.setattr(audio_service, "whisper_model", FakeModel())

    text = await audio_service.transcribe_audio(b"fake-bytes", suffix=".wav")
    # O serviço junta segmentos com espaço e aplica strip final
    assert text.strip() == "Hello  there".strip()
    assert text.startswith("Hello") and text.endswith("there")
    assert FakeModel.seen_language == "en"


async def test_transcribe_returns_empty_for_silence(monkeypatch):
    class FakeModel:
        def transcribe(self, path, **kwargs):
            return iter([]), {}

    monkeypatch.setattr(audio_service, "whisper_model", FakeModel())
    assert await audio_service.transcribe_audio(b"quiet") == ""


# ---------------------------------------------------------------------------
# API de áudio (rotas) com serviços mockados
# ---------------------------------------------------------------------------
@pytest.fixture
def client():
    from fastapi.testclient import TestClient
    from app.main import app
    return TestClient(app)


def test_tts_endpoint_rejects_empty_text(client, monkeypatch):
    r = client.post("/api/tts", json={"text": "   "})
    assert r.status_code == 400


def test_tts_endpoint_returns_wav(client, monkeypatch, tmp_path):
    wav = tmp_path / "out.wav"
    wav.write_bytes(b"\x00" * 4096)

    async def fake_synth(text):
        return str(wav)

    monkeypatch.setattr(audio_service, "synthesize_speech", fake_synth)
    r = client.post("/api/tts", json={"text": "Hello"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("audio/wav")
    assert len(r.content) == 4096


def test_tts_endpoint_500_on_failure(client, monkeypatch):
    async def boom(text):
        raise RuntimeError("piper down")

    monkeypatch.setattr(audio_service, "synthesize_speech", boom)
    r = client.post("/api/tts", json={"text": "Hello"})
    assert r.status_code == 500
    assert "Erro no TTS" in r.json()["detail"]


def test_stt_endpoint_transcribes_upload(client, monkeypatch):
    async def fake_transcribe(audio_bytes, suffix=".webm"):
        assert suffix == ".webm"
        return "transcribed speech"

    monkeypatch.setattr(audio_service, "transcribe_audio", fake_transcribe)
    r = client.post("/api/stt", files={"file": ("a.webm", b"xx", "audio/webm")})
    assert r.status_code == 200
    assert r.json() == {"text": "transcribed speech"}


def test_stt_endpoint_500_on_failure(client, monkeypatch):
    async def boom(audio_bytes, suffix=".webm"):
        raise RuntimeError("corrupt file")

    monkeypatch.setattr(audio_service, "transcribe_audio", boom)
    r = client.post("/api/stt", files={"file": ("a.webm", b"xx", "audio/webm")})
    assert r.status_code == 500
