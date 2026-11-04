import json
import logging

import httpx

from app.config import settings

logger = logging.getLogger("piet.help")

HELP_PROMPT_TEMPLATE = """The student is stuck and needs help answering your last message.
Your last message to the student was: "{last_message}"

Generate exactly 3 simple, short, and natural English responses that DIRECTLY ANSWER or react to this specific message.
The English vocabulary must be very simple (beginner level, A1/A2).
For each English phrase, provide an accurate Portuguese translation.

Respond with a JSON object containing a "suggestions" list of 3 items:
{{
  "suggestions": [
    {{"en": "I like it very much.", "pt": "Eu gosto muito disso."}},
    {{"en": "It is my favorite.", "pt": "É o meu favorito."}},
    {{"en": "I am not sure yet.", "pt": "Ainda não tenho certeza."}}
  ]
}}
"""

async def get_help_suggestions(last_piet_message: str) -> list:
    prompt = HELP_PROMPT_TEMPLATE.format(last_message=last_piet_message)
    
    messages = [
        {"role": "system", "content": "You are a helpful English teacher assistant that outputs strict, valid JSON only."},
        {"role": "user", "content": prompt}
    ]
    
    fallback_pool = [
        {"en": "I need a moment to think.", "pt": "Preciso de um momento para pensar."},
        {"en": "Can you repeat the question?", "pt": "Você pode repetir a pergunta?"},
        {"en": "I don't know how to say it.", "pt": "Eu não sei como dizer isso."}
    ]

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                f"{settings.ollama_base_url}/api/chat",
                json={
                    "model": settings.ollama_model,
                    "messages": messages,
                    "stream": False,
                    "format": "json",
                    "options": {
                        # Andaime pedagógico: temperatura BAIXA e configurável
                        # (help_temperature). O objetivo aqui é estabilidade do
                        # JSON e sugestões previsíveis, não criatividade; por
                        # isso a calibração >0.5 se aplica apenas ao chat.
                        "temperature": settings.help_temperature,
                        "num_predict": 140,
                        "num_ctx": 2048
                    }
                }
            )
            response.raise_for_status()
            data = response.json()
            content = data.get("message", {}).get("content", "")
            
            # Limpeza de markdown
            content = content.strip()
            content = content.replace("```json", "").replace("```", "").strip()
            
            parsed = json.loads(content)
            
            raw_items = []
            if isinstance(parsed, list):
                raw_items = parsed
            elif isinstance(parsed, dict):
                for key in ["suggestions", "responses", "options", "items"]:
                    if key in parsed and isinstance(parsed[key], list):
                        raw_items = parsed[key]
                        break
                if not raw_items and "en" in parsed and "pt" in parsed:
                    raw_items = [parsed]
            
            valid_suggestions = []
            for item in raw_items:
                if isinstance(item, dict) and "en" in item and "pt" in item:
                    en_text = str(item["en"]).strip()
                    pt_text = str(item["pt"]).strip()
                    if en_text and pt_text:
                        valid_suggestions.append({"en": en_text, "pt": pt_text})
            
            # Completa até 3 opções caso o modelo tenha gerado 1 ou 2, garantindo a RN05
            for fb in fallback_pool:
                if len(valid_suggestions) >= 3:
                    break
                if not any(s["en"].lower() == fb["en"].lower() for s in valid_suggestions):
                    valid_suggestions.append(fb)
            
            if len(valid_suggestions) >= 3:
                return valid_suggestions[:3]
            
            raise ValueError("Could not extract at least 3 valid suggestions")
                
    except Exception as e:
        logger.warning("[PIET] Falha ao gerar sugestões de ajuda (Ollama local). Usando fallback. Erro: %s", e)
        return fallback_pool
