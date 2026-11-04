import pytest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
from app.config import settings
from app.services.help_service import get_help_suggestions
from app.services.chat_service import get_piet_response
from app.services.memory_service import save_event, get_pedagogical_summary, get_student_topics

@pytest.mark.asyncio
async def test_rn01_rf01_free_topic_opening():
    """Valida RN01/RF01: PIET não impõe currículo fixo e aceita o tema livre do aluno."""
    session_id = "test-session-rn01"
    
    # Aluno escolhe tema livre
    topic = "music and playing guitar"
    response = await get_piet_response(f"I want to talk about {topic}.", history=[], session_id=session_id)
    
    # PIET responde contextualizado ao tema
    assert len(response.strip()) > 0
    assert any(w in response.lower() for w in ["music", "guitar", "play", "instrument", "song", "like"])

def test_rn03_rn04_timing_settings():
    """Valida as configurações de silêncio e extensão de tempo (RN03 e RN04)."""
    # RN03 (calibrada nov/2026): Gatilho de silêncio de 10 segundos
    assert settings.silence_timeout_seconds == 10, "RN03 exige janela de 10 segundos para silêncio"
    
    # RN04 (calibrada nov/2026): Extensão de tempo de 15 segundos
    assert settings.thinking_extension_seconds == 15, "RN04 exige extensão de 15 segundos para reflexão"

@pytest.mark.asyncio
async def test_rn05_rn06_scaffolding_composition():
    """Valida RN05 e RN06: Modo de ajuda fornece exatamente 3 opções com metadados indissociáveis."""
    suggestions = await get_help_suggestions("What did you do last weekend?")
    
    # RN05: Mínimo e exatamente 3 opções
    assert len(suggestions) == 3, "RN05: Devem ser geradas exatamente 3 frases de sugestão"
    
    for item in suggestions:
        # RN06: Tradução e texto em inglês obrigatórios
        assert "en" in item and len(item["en"]) > 0
        assert "pt" in item and len(item["pt"]) > 0
