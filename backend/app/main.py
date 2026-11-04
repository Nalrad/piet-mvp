import asyncio
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import List, Optional

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.config import settings
from app.services.ollama_service import check_ollama_health
from app.services.chat_service import get_piet_chat_payload, remove_emojis
from app.services.memory_service import init_db, save_event, get_student_topics
from app.services.audio_service import cleanup_old_audio
from app.api.audio import router as audio_router
from app.api.help import router as help_router
from app.api.memory import router as memory_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger("piet")


async def _maintenance_loop():
    """Tarefa periódica de higiene (P2-4): coleta WAVs antigos do TTS."""
    while True:
        try:
            cleanup_old_audio()
        except Exception as e:  # nunca derruba o servidor por GC
            logger.warning("[PIET] Manutenção de áudio falhou: %s", e)
        await asyncio.sleep(3600)  # a cada 1h


@asynccontextmanager
async def lifespan(app: FastAPI):
    # P2-7: init_db sai do import para o lifespan — sem efeitos colaterais ao
    # apenas importar app.main (ex.: em testes).
    init_db()
    cleanup_old_audio()
    task = asyncio.create_task(_maintenance_loop())
    yield
    task.cancel()


app = FastAPI(title=settings.app_name, lifespan=lifespan)
app.include_router(audio_router)
app.include_router(help_router)
app.include_router(memory_router)

# Resolve o diretório estático tanto da raiz do repositório quanto de dentro de backend
CURRENT_FILE_DIR = Path(__file__).resolve().parent
STATIC_DIR = CURRENT_FILE_DIR.parent / "static"
if not STATIC_DIR.exists():
    STATIC_DIR = Path("static").resolve()

# Serve arquivos estáticos (HTML, CSS, JS, áudios)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
async def root():
    """Entrega a interface web do PIET na rota raiz."""
    index_path = STATIC_DIR / "index.html"
    if index_path.exists():
        return FileResponse(index_path)
    return {"status": "ok", "service": settings.app_name}


class Message(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    message: str
    # P2: default mutable corrigido para default_factory; Optional removido
    # pois None nunca é um valor aceito pelo contrato do frontend.
    history: List[Message] = Field(default_factory=list)
    session_id: str = "default-session"


@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "service": settings.app_name,
        "environment": "local",
        "chat_provider": settings.chat_provider,
    }


@app.get("/api/config")
async def client_config():
    """P2-6: fonte única de verdade dos tempos pedagógicos (RN03/RN04).

    Calibração nov/2026: ciclo de silêncio = 10s; extensão "Estou pensando" = 15s.
    O frontend lê estes valores em vez de manter timeouts hardcoded, permitindo
    ajustá-los apenas via .env (SILENCE_TIMEOUT_SECONDS / THINKING_EXTENSION_SECONDS).
    """
    return {
        "silence_timeout_ms": settings.silence_timeout_seconds * 1000,
        "thinking_extension_ms": settings.thinking_extension_seconds * 1000,
        "chat_temperature": settings.chat_temperature,
        "help_temperature": settings.help_temperature,
        "tts_enabled": settings.tts_enabled,
        "stt_enabled": settings.stt_enabled,
        "chat_provider": settings.chat_provider,
    }


@app.get("/api/ollama/health")
async def ollama_health():
    return await check_ollama_health()


# ---------------------------------------------------------------------------
# Rate limiting simples em memória (P3-12): protege o provedor em nuvem e o
# custo por sessão. Não é substituto de um WAF, mas evita abuso acidental.
# ---------------------------------------------------------------------------
_RATE_WINDOW_SECONDS = 60
_RATE_MAX_REQUESTS = 30
_rate_buckets: dict[str, list[float]] = {}


def _is_rate_limited(key: str) -> bool:
    now = time.monotonic()
    bucket = [t for t in _rate_buckets.get(key, []) if now - t < _RATE_WINDOW_SECONDS]
    if len(bucket) >= _RATE_MAX_REQUESTS:
        _rate_buckets[key] = bucket
        return True
    bucket.append(now)
    _rate_buckets[key] = bucket
    # limpeza ocasional para não crescer sem limite
    if len(_rate_buckets) > 1000:
        for k in [k for k, v in _rate_buckets.items() if not v or now - v[-1] > 300]:
            _rate_buckets.pop(k, None)
    return False


@app.post("/api/chat")
async def chat(request: ChatRequest, http_request: Request):
    """Recebe a mensagem atual e o histórico da conversa, retornando a resposta e tradução."""
    rate_key = f"{http_request.client.host if http_request.client else 'unknown'}:{request.session_id}"
    if _is_rate_limited(rate_key):
        return {
            "piet_response": "You are sending messages very fast. Let's pause a bit and keep practicing slowly.",
            "translation": "Você está enviando mensagens muito rápido. Vamos pausar um pouco e continuar praticando devagar.",
        }

    clean_message = remove_emojis(request.message)
    # Se for a primeira resposta do usuário na sessão (abertura dinâmica RF01/RF02), salva como tópico
    existing_topics = get_student_topics(request.session_id)
    if not existing_topics and clean_message:
        clean_topic = clean_message.strip()
        if len(clean_topic) <= 100:
            save_event(request.session_id, "topic", clean_topic)

    # Converte os objetos Pydantic para dicionários para enviar ao provedor de IA
    history_dicts = [msg.model_dump() for msg in request.history]
    payload = await get_piet_chat_payload(clean_message, history_dicts, request.session_id)
    return {
        "piet_response": payload["piet_response"],
        "translation": payload.get("translation", "")
    }
