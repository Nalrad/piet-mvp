import pytest
from fastapi.testclient import TestClient
import sys
from pathlib import Path

# Garante acesso ao módulo app dentro de backend
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
from app.main import app

client = TestClient(app)

def test_api_health():
    """Valida o endpoint base de integridade do serviço."""
    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["service"] == "PIET MVP"
    assert data["environment"] == "local"

def test_ollama_health():
    """Valida a conectividade e disponibilidade do modelo no Ollama."""
    response = client.get("/api/ollama/health")
    assert response.status_code == 200
    data = response.json()
    assert "ollama_online" in data
    assert data["ollama_online"] is True
    assert data["model_available"] is True

def test_root_index_html():
    """Valida a entrega da interface gráfica do PIET na rota raiz."""
    response = client.get("/")
    assert response.status_code == 200
    assert "PIET" in response.text
    assert "chat-box" in response.text
    assert "intervention-menu" in response.text
