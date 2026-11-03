import pytest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
from app.main import app
from app.services.memory_service import (
    save_event,
    get_pedagogical_summary,
    get_student_topics,
    get_autonomy_stats
)
from fastapi.testclient import TestClient

client = TestClient(app)

def test_save_and_retrieve_memory_events():
    """Valida gravação e recuperação de eventos de memória pedagógica."""
    session_id = "test-mem-session-1"
    
    event1 = save_event(session_id, "topic", "travel and aviation")
    assert event1 is not None
    assert event1.id > 0
    
    event2 = save_event(session_id, "difficulty", "verb conjugation in past tense")
    assert event2 is not None
    
    event3 = save_event(session_id, "help_chosen", "I don't know how to say it.")
    assert event3 is not None
    
    topics = get_student_topics(session_id)
    assert "travel and aviation" in topics
    
    summary = get_pedagogical_summary(session_id)
    assert "travel and aviation" in summary
    assert "verb conjugation in past tense" in summary
    assert "Padrões de ajuda" in summary

def test_autonomy_stats_calculation():
    """Valida o cálculo do score de autonomia conforme a Seção 07 do Blueprint."""
    session_id = "test-autonomy-session"
    
    # Registra eventos normais e eventos de ajuda
    save_event(session_id, "topic", "technology")
    save_event(session_id, "silence_thinking", "thinking 10s")
    save_event(session_id, "help_requested", "last question")
    save_event(session_id, "help_chosen", "I need a moment to think.")
    
    stats = get_autonomy_stats(session_id)
    assert stats["session_id"] == session_id
    assert stats["total_events"] == 4
    assert stats["help_requests"] == 2
    assert "autonomy_score" in stats
    assert "autonomy_level" in stats

def test_memory_api_endpoints():
    """Valida os endpoints REST da API de Memória."""
    session_id = "test-api-mem-session"
    
    # POST /api/memory/event
    r_post = client.post("/api/memory/event", json={
        "session_id": session_id,
        "event_type": "topic",
        "content": "cooking and food"
    })
    assert r_post.status_code == 200
    assert r_post.json()["status"] == "success"
    
    # GET /api/memory/events/{session_id}
    r_get = client.get(f"/api/memory/events/{session_id}")
    assert r_get.status_code == 200
    data = r_get.json()
    assert data["total_events"] >= 1
    
    # GET /api/memory/summary/{session_id}
    r_sum = client.get(f"/api/memory/summary/{session_id}")
    assert r_sum.status_code == 200
    assert "cooking and food" in r_sum.json()["summary"]
    
    # GET /api/memory/autonomy/{session_id}
    r_auto = client.get(f"/api/memory/autonomy/{session_id}")
    assert r_auto.status_code == 200
    assert "autonomy_score" in r_auto.json()
    
    # GET /api/memory/topics/{session_id}
    r_top = client.get(f"/api/memory/topics/{session_id}")
    assert r_top.status_code == 200
    assert "cooking and food" in r_top.json()["topics"]
