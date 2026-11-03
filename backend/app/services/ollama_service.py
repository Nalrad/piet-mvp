import httpx
from app.config import settings

async def check_ollama_health() -> dict:
    """Verifica se o Ollama está rodando e se o modelo está disponível."""
    try:
        async with httpx.AsyncClient() as client:
            # Chama a API do Ollama que lista os modelos instalados
            response = await client.get(f"{settings.ollama_base_url}/api/tags", timeout=2.0)
            response.raise_for_status()
            data = response.json()
            
            # Extrai os nomes dos modelos e verifica se o nosso está lá
            models = [m.get("name") for m in data.get("models", [])]
            model_available = any(settings.ollama_model in m for m in models)
            
            return {
                "ollama_online": True,
                "model_configured": settings.ollama_model,
                "model_available": model_available,
                "available_models": models
            }
    except Exception as e:
        return {
            "ollama_online": False,
            "error": str(e)
        }
