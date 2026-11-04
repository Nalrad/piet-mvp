import asyncio
import logging
import os
import shutil
import sys
import tempfile
import time
import uuid
from pathlib import Path

from app.config import settings

logger = logging.getLogger("piet.audio")

# Caminhos exatos baseados na sua estrutura atual
MODELS_DIR = Path.home() / "piet-models" / "tts"
TTS_MODEL = MODELS_DIR / "en_US-lessac-medium.onnx"
# Diretório de áudio agora vem das Settings (antes era um caminho absoluto
# hardcoded para ~/piet-mvp, que quebrava em qualquer checkout fora de casa).
AUDIO_DIR = Path(settings.audio_dir)
AUDIO_DIR.mkdir(parents=True, exist_ok=True)


def cleanup_old_audio(retention_hours: int = None) -> int:
    """Remove WAVs sintetizados mais antigos que o período de retenção.

    Cada turno de fala do PIET gera um novo arquivo em storage/audio; sem GC o
    diretório cresce indefinidamente (P2-4). Retorna quantos arquivos foram removidos.
    """
    retention_hours = (
        settings.audio_retention_hours if retention_hours is None else retention_hours
    )
    cutoff = time.time() - retention_hours * 3600
    removed = 0
    try:
        for f in AUDIO_DIR.glob("piet_*.wav"):
            try:
                if f.stat().st_mtime < cutoff:
                    f.unlink()
                    removed += 1
            except OSError:
                pass
    except OSError as e:
        logger.warning("[PIET] GC de áudio falhou: %s", e)
    if removed:
        logger.info("[PIET] GC de áudio: %s WAV(s) antigo(s) removido(s)", removed)
    return removed


def _load_whisper_model():
    """Carrega o Whisper sob demanda (lazy), com aviso claro se a lib não estiver
    instalada — antes isso derrubava todo o startup da aplicação em import."""
    try:
        from faster_whisper import WhisperModel
    except ImportError as e:
        raise RuntimeError(
            "faster-whisper não está instalado; STT indisponível. "
            "Instale com: pip install -r backend/requirements.txt"
        ) from e
    # int8 na CPU para ser rápido sem GPU
    return WhisperModel("base.en", device="cpu", compute_type="int8")


whisper_model = None


def get_whisper_model():
    """Retorna o modelo carregado (lazy). Se um modelo já foi injetado — inclusive
    diretamente via `audio_service.whisper_model = ...` em testes — ele é usado."""
    global whisper_model
    if whisper_model is None:
        whisper_model = _load_whisper_model()
    return whisper_model


async def resolve_whisper_model():
    """Resolver de modelo usado pela transcrição.

    Mantém compatibilidade com monkeypatch direto do atributo de módulo
    (`whisper_model`) e com o resolver (`get_whisper_model`).
    """
    if whisper_model is not None:
        return whisper_model
    return get_whisper_model()

def get_piper_cmd() -> str:
    """Retorna o executável correto do Piper TTS (priorizando o virtualenv para evitar colisão com /usr/bin/piper)."""
    venv_piper = Path(sys.executable).parent / "piper"
    if venv_piper.exists() and os.access(venv_piper, os.X_OK):
        return str(venv_piper)
    which_piper = shutil.which("piper")
    if which_piper and which_piper != "/usr/bin/piper":
        return which_piper
    return "piper"

async def transcribe_audio(audio_bytes: bytes, suffix: str = ".webm") -> str:
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as temp:
        temp.write(audio_bytes)
        temp_path = temp.name

    def _transcribe():
        model = get_whisper_model()
        segments, _ = model.transcribe(temp_path, language="en", beam_size=1)
        return " ".join([s.text for s in segments]).strip()

    # resolve_whisper_model permite monkeypatch direto de `whisper_model`
    # (usado nos testes unitários); na prática retorna o mesmo modelo lazy.
    await resolve_whisper_model()
    text = await asyncio.to_thread(_transcribe)
    Path(temp_path).unlink(missing_ok=True)
    return text

async def synthesize_speech(text: str) -> str:
    from app.services.chat_service import remove_emojis
    clean_text = remove_emojis(text)
    if not clean_text:
        clean_text = "..."

    audio_filename = f"piet_{uuid.uuid4().hex}.wav"
    audio_path = AUDIO_DIR / audio_filename

    cmd = [
        get_piper_cmd(),
        "--model", str(TTS_MODEL),
        "--output_file", str(audio_path),
        "--sentence_silence", "0.2"
    ]

    process = await asyncio.create_subprocess_exec(
        *cmd,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE
    )
    stdout, stderr = await process.communicate(input=clean_text.encode("utf-8"))

    if process.returncode != 0 or not audio_path.exists():
        err_msg = stderr.decode("utf-8", errors="ignore") if stderr else "Unknown error"
        raise RuntimeError(f"Erro ao executar Piper TTS: {err_msg}")

    return str(audio_path)
