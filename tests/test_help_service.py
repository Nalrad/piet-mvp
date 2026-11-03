import pytest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
from app.main import app
from app.services.help_service import get_help_suggestions
from fastapi.testclient import TestClient

client = TestClient(app)

@pytest.mark.asyncio
async def test_get_help_suggestions_structure():
    """Valida que o serviço de ajuda retorna exatamente 3 opções com 'en' e 'pt' (RN05 e RN06)."""
    last_message = "What kind of movies do you like?"
    suggestions = await get_help_suggestions(last_message)
    
    assert isinstance(suggestions, list)
    assert len(suggestions) == 3, "RN05 exige exatamente 3 opções de suporte"
    
    for item in suggestions:
        assert "en" in item, "RN06 exige frase em inglês"
        assert "pt" in item, "RN06 exige tradução indissociável para português"
        assert len(item["en"].strip()) > 0
        assert len(item["pt"].strip()) > 0

def test_help_api_endpoint():
    """Valida a rota /api/help com a estrutura esperada pelo frontend."""
    response = client.post("/api/help", json={
        "last_piet_message": "Where are you from?"
    })
    assert response.status_code == 200
    data = response.json()
    assert "suggestions" in data
    assert len(data["suggestions"]) == 3
    for sug in data["suggestions"]:
        assert "en" in sug
        assert "pt" in sug
