import logging
import os
from datetime import datetime, timezone
from sqlalchemy import create_engine, Column, Integer, String, Text, DateTime
from sqlalchemy.orm import declarative_base, sessionmaker

logger = logging.getLogger("piet.memory")


def _utcnow() -> datetime:
    """Agora em UTC com fuso (substitui datetime.utcnow, deprecated)."""
    return datetime.now(timezone.utc)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DB_PATH = os.path.join(BASE_DIR, "storage", "piet.db")
DATABASE_URL = f"sqlite:///{DB_PATH}"

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

class PedagogicalMemory(Base):
    __tablename__ = "pedagogical_memory"
    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String, index=True)
    event_type = Column(String, index=True)
    content = Column(Text)
    timestamp = Column(DateTime, default=_utcnow)

def init_db():
    """Cria as tabelas do banco pedagógico.

    Chamado pelo lifespan do FastAPI (app.main), não mais em import do módulo.
    """
    Base.metadata.create_all(bind=engine)
    logger.info("[OK] Banco de dados inicializado em: %s", DB_PATH)

def save_event(session_id: str, event_type: str, content: str):
    db = SessionLocal()
    try:
        new_event = PedagogicalMemory(
            session_id=session_id,
            event_type=event_type,
            content=content
        )
        db.add(new_event)
        db.commit()
        db.refresh(new_event)
        return new_event
    except Exception as e:
        db.rollback()
        logger.error("[ERRO] Ao salvar evento de memória: %s", e)
        return None
    finally:
        db.close()

def get_pedagogical_summary(session_id: str, limit: int = 10) -> str:
    """Recupera os últimos eventos da sessão e monta um resumo pedagógico com análise de padrões."""
    db = SessionLocal()
    try:
        events = db.query(PedagogicalMemory).filter(
            PedagogicalMemory.session_id == session_id
        ).order_by(PedagogicalMemory.timestamp.asc()).limit(limit).all()
        
        if not events:
            return "Este é um aluno novo. Não há histórico registrado."
        
        topics = []
        difficulties = []
        help_patterns = {}
        
        for e in events:
            if e.event_type == "topic":
                topics.append(e.content)
            elif e.event_type == "difficulty":
                difficulties.append(e.content)
            elif e.event_type == "help_chosen":
                help_patterns[e.content] = help_patterns.get(e.content, 0) + 1
        
        summary_parts = []
        
        if topics:
            summary_parts.append("Tópicos de interesse do aluno:")
            for topic in topics:
                summary_parts.append(f"  - {topic}")
        
        if difficulties:
            summary_parts.append("\nDificuldades relatadas:")
            for diff in difficulties:
                summary_parts.append(f"  - {diff}")
        
        if help_patterns:
            summary_parts.append("\nPadrões de ajuda (indica onde o aluno mais trava):")
            for phrase, count in sorted(help_patterns.items(), key=lambda x: x[1], reverse=True):
                summary_parts.append(f"  - '{phrase}' foi escolhido {count} vez(es)")
            
            most_common = max(help_patterns, key=help_patterns.get)
            if "don't know how to say it" in most_common.lower():
                summary_parts.append("\nADAPTAÇÃO RECOMENDADA: O aluno tem dificuldade em formular frases. Seja extremamente sucinto (máximo 1 frase curta) e ofereça opções de múltipla escolha quando possível.")
            elif "repeat the question" in most_common.lower():
                summary_parts.append("\nADAPTAÇÃO RECOMENDADA: O aluno precisa de mais tempo para processar. Use vocabulário muito simples e faça apenas uma pergunta direta por vez.")
        
        if not summary_parts:
            return "Histórico existente, mas sem detalhes pedagógicos específicos ainda."
            
        return "CONTEXTO PEDAGÓGICO DO ALUNO:\n" + "\n".join(summary_parts)
    finally:
        db.close()

def get_student_topics(session_id: str) -> list:
    """Retorna os tópicos de interesse registrados para o aluno."""
    db = SessionLocal()
    try:
        events = db.query(PedagogicalMemory).filter(
            PedagogicalMemory.session_id == session_id,
            PedagogicalMemory.event_type == "topic"
        ).all()
        return [e.content for e in events]
    finally:
        db.close()

def get_autonomy_stats(session_id: str) -> dict:
    """Calcula o índice de autonomia do aluno baseado no uso de ajuda e silêncio (Blueprint Seção 07)."""
    db = SessionLocal()
    try:
        events = db.query(PedagogicalMemory).filter(
            PedagogicalMemory.session_id == session_id
        ).all()
        
        help_count = sum(1 for e in events if e.event_type in ("help_requested", "help_chosen"))
        # P1-1 (bug corrigido): o frontend registra o silêncio automático da RN03
        # como "silence_detected"; ele contava 0 na métrica, inflando a autonomia.
        silence_count = sum(
            1 for e in events
            if e.event_type in ("silence_thinking", "silence_timeout", "silence_detected")
        )
        topic_count = sum(1 for e in events if e.event_type == "topic")
        total_interactions = len(events)
        
        # Métrica: quanto menor a dependência de ajuda em relação ao total, maior a autonomia
        if total_interactions == 0:
            autonomy_score = 100
            level = "Iniciando"
        else:
            support_needed = help_count + (silence_count * 0.5)
            score = max(0, 100 - int((support_needed / max(total_interactions, 1)) * 100))
            autonomy_score = min(100, score)
            if autonomy_score >= 80:
                level = "Alta Autonomia"
            elif autonomy_score >= 50:
                level = "Média Autonomia"
            else:
                level = "Necessita Andaime Pedagógico"
                
        return {
            "session_id": session_id,
            "total_events": total_interactions,
            "help_requests": help_count,
            "silence_interventions": silence_count,
            "topics_discussed": topic_count,
            "autonomy_score": autonomy_score,
            "autonomy_level": level
        }
    finally:
        db.close()

