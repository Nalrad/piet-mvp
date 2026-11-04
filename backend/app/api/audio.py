import logging
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from app.services import audio_service

logger = logging.getLogger("piet.audio_api")

router = APIRouter()


@router.post("/api/tts")
async def text_to_speech(payload: dict):
    text = (payload.get("text") or "").strip()

    if not text:
        raise HTTPException(status_code=400, detail="Texto vazio.")

    try:
        audio_path = await audio_service.synthesize_speech(text)
    except FileNotFoundError as error:
        # Piper ausente/caminho inválido -> serviço indisponível (não erro do aluno)
        raise HTTPException(
            status_code=503,
            detail="TTS indisponível: verifique a instalação do Piper.",
        ) from error
    except Exception as error:
        logger.error("[PIET] Erro no TTS: %s", error)
        raise HTTPException(status_code=500, detail="Erro no TTS.")

    return FileResponse(
        path=audio_path,
        media_type="audio/wav",
        filename=Path(audio_path).name,
    )


@router.post("/api/stt")
async def speech_to_text(file: UploadFile = File(...)):
    audio_bytes = await file.read()
    suffix = Path(file.filename or "audio.webm").suffix or ".webm"

    try:
        text = await audio_service.transcribe_audio(
            audio_bytes,
            suffix=suffix,
        )
    except Exception as error:
        logger.error("[PIET] Erro no STT: %s", error)
        raise HTTPException(status_code=500, detail="Erro no STT.")

    return {"text": text}
