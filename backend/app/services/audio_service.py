import asyncio
import os
import shutil
import sys
import tempfile
import uuid
from pathlib import Path
from faster_whisper import WhisperModel

# Caminhos exatos baseados na sua estrutura atual
MODELS_DIR = Path.home() / "piet-models" / "tts"
TTS_MODEL = MODELS_DIR / "en_US-lessac-medium.onnx"
AUDIO_DIR = Path.home() / "piet-mvp" / "backend" / "storage" / "audio"
AUDIO_DIR.mkdir(parents=True, exist_ok=True)

def get_piper_cmd() -> str:
    """Retorna o executável correto do Piper TTS (priorizando o virtualenv para evitar colisão com /usr/bin/piper)."""
    venv_piper = Path(sys.executable).parent / "piper"
    if venv_piper.exists() and os.access(venv_piper, os.X_OK):
        return str(venv_piper)
    which_piper = shutil.which("piper")
    if which_piper and which_piper != "/usr/bin/piper":
        return which_piper
    return "piper"

# Carrega o Whisper na memória ao iniciar (int8 para ser rápido na CPU)
whisper_model = WhisperModel("base.en", device="cpu", compute_type="int8")

async def transcribe_audio(audio_bytes: bytes, suffix: str = ".webm") -> str:
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as temp:
        temp.write(audio_bytes)
        temp_path = temp.name

    def _transcribe():
        segments, _ = whisper_model.transcribe(temp_path, language="en", beam_size=1)
        return " ".join([s.text for s in segments]).strip()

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
