from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from app.services.memory_service import save_event, SessionLocal, PedagogicalMemory

router = APIRouter(prefix="/api/memory", tags=["memory"])

class MemoryEvent(BaseModel):
    session_id: str
    event_type: str
    content: str

@router.post("/event")
def create_memory_event(event: MemoryEvent):
    """Salva um evento de memória pedagógica."""
    result = save_event(
        session_id=event.session_id,
        event_type=event.event_type,
        content=event.content
    )
    if result:
        return {"status": "success", "id": result.id}
    else:
        raise HTTPException(status_code=500, detail="Erro ao salvar evento")

@router.get("/events/{session_id}")
def get_session_events(session_id: str):
    """Retorna todos os eventos de uma sessão específica."""
    db = SessionLocal()
    try:
        events = db.query(PedagogicalMemory).filter(
            PedagogicalMemory.session_id == session_id
        ).all()
        return {
            "session_id": session_id,
            "total_events": len(events),
            "events": [
                {
                    "id": e.id,
                    "event_type": e.event_type,
                    "content": e.content,
                    "timestamp": e.timestamp.isoformat()
                }
                for e in events
            ]
        }
    finally:
        db.close()

@router.get("/summary/{session_id}")
def get_session_summary(session_id: str):
    """Retorna o resumo pedagógico compilado da sessão."""
    from app.services.memory_service import get_pedagogical_summary
    summary = get_pedagogical_summary(session_id)
    return {"session_id": session_id, "summary": summary}

@router.get("/autonomy/{session_id}")
def get_session_autonomy(session_id: str):
    """Retorna a métrica e análise de autonomia da sessão (Blueprint Seção 07)."""
    from app.services.memory_service import get_autonomy_stats
    return get_autonomy_stats(session_id)

@router.get("/topics/{session_id}")
def get_session_topics(session_id: str):
    """Retorna a lista de tópicos discutidos pelo aluno."""
    from app.services.memory_service import get_student_topics
    topics = get_student_topics(session_id)
    return {"session_id": session_id, "topics": topics}

