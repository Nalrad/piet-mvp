import os
from pathlib import Path
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import List, Optional
from app.config import settings
from app.services.ollama_service import check_ollama_health
from app.services.chat_service import get_piet_response, get_piet_chat_payload, remove_emojis
from app.services.memory_service import init_db, save_event, get_student_topics
from app.api.audio import router as audio_router
from app.api.help import router as help_router
from app.api.memory import router as memory_router

# Inicializa banco de dados SQLite na inicialização
init_db()

app = FastAPI(title=settings.app_name)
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
    history: Optional[List[Message]] = []
    session_id: str = "default-session"  

@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "service": settings.app_name,
        "environment": "local"
    }

@app.get("/api/ollama/health")
async def ollama_health():
    return await check_ollama_health()

@app.post("/api/chat")
async def chat(request: ChatRequest):
    """Recebe a mensagem atual e o histórico da conversa, retornando a resposta e tradução."""
    clean_message = remove_emojis(request.message)
    # Se for a primeira resposta do usuário na sessão (abertura dinâmica RF01/RF02), salva como tópico
    existing_topics = get_student_topics(request.session_id)
    if not existing_topics and clean_message:
        clean_topic = clean_message.strip()
        if len(clean_topic) <= 100:
            save_event(request.session_id, "topic", clean_topic)

    # Converte os objetos Pydantic para dicionários para enviar ao Ollama
    history_dicts = [msg.model_dump() for msg in request.history]
    payload = await get_piet_chat_payload(clean_message, history_dicts, request.session_id)
    return {
        "piet_response": payload["piet_response"],
        "translation": payload.get("translation", "")
    }
