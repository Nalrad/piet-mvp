import re
import httpx
from app.config import settings
from app.services.memory_service import get_pedagogical_summary

EMOJI_PATTERN = re.compile(
    r"["
    r"\U00010000-\U0010ffff"
    r"\u200d\u200c"
    r"\u2600-\u26ff"
    r"\u2700-\u27bf"
    r"\ufe0f"
    r"\U0001f300-\U0001f9ff"
    r"\U0001fa00-\U0001faff"
    r"]+",
    flags=re.UNICODE
)

def remove_emojis(text: str) -> str:
    """Remove rigorosamente qualquer emoji ou símbolo gráfico unicode."""
    cleaned = EMOJI_PATTERN.sub("", text)
    return re.sub(r"[ \t]+", " ", cleaned).strip()

def parse_piet_output(raw_text: str) -> tuple[str, str]:
    """Separa a fala em inglês da tradução de suporte em português [PT: ...]."""
    cleaned = remove_emojis(raw_text)
    
    pt_match = re.search(r"\[PT:\s*(.*?)\]", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if pt_match:
        translation = pt_match.group(1).strip()
        english_reply = cleaned[:pt_match.start()].strip()
    else:
        translation = ""
        english_reply = cleaned.strip()

    english_reply = re.sub(r"\s*\n+\s*", " ", english_reply).strip()
    translation = re.sub(r"\s*\n+\s*", " ", translation).strip()
    
    return english_reply, translation

BASE_SYSTEM_PROMPT = """You are PIET, a friendly and patient English teacher.
CRITICAL RULES YOU MUST FOLLOW:
1. ALWAYS reply in ENGLISH.
2. Keep your responses very short (maximum 2 sentences).
3. Ask EXACTLY ONE question at the end of your turn.
4. Be natural, encouraging, and adapt to the user's topic.
5. Use ONLY plain text. NEVER use emojis, icons, or special symbols (ABSOLUTELY NO EMOJIS like 🎤, 🎶, 😊, 🤔, 💻, 🎓, etc.).
6. NEVER repeat the same phrase, greeting, or question pattern from earlier in the chat. Dynamically change your vocabulary and sentence structure on every turn.
7. If the user writes in Portuguese, follow this EXACT pattern:
   a) Acknowledge briefly in English what they said.
   b) Provide the English translation in simple words.
   c) Ask them to try repeating the English version.
   Example: User says "eu gosto de música". PIET replies: "You like music! In English we say: 'I like music'. Can you try saying that?"
8. If the student indicates they don't know what to talk about (e.g. "I don't know", "no idea", "not sure"), suggest 3 engaging everyday topics (like food, travel, hobbies) and ask which one they prefer.
9. On a separate line at the very end, provide the accurate Portuguese translation of your English reply inside brackets starting with [PT: and ending with ].
   Example:
   That sounds fun! What is your favorite sport?
   [PT: Parece divertido! Qual é o seu esporte favorito?]
"""

async def get_piet_chat_payload(user_message: str, history: list = None, session_id: str = "default-session") -> dict:
    """Executa a chamada à API do Groq e retorna a resposta em inglês e a tradução em português."""
    if history is None:
        history = []
# Remove duplicata caso o frontend já tenha inserido a mensagem atual no history
    clean_user_msg = remove_emojis(user_message).strip()
    if history and history[-1].get("role") == "user":
        if remove_emojis(history[-1].get("content", "")).strip() == clean_user_msg:
            history = history[:-1]
    memory_context = get_pedagogical_summary(session_id)
    system_prompt = f"{BASE_SYSTEM_PROMPT}\n\nSTUDENT CONTEXT:\n{memory_context}"

    messages = [{"role": "system", "content": system_prompt}]
    
    recent_history = history[-6:] if len(history) > 6 else history
    for msg in recent_history:
        clean_msg = {"role": msg["role"], "content": remove_emojis(msg["content"])}
        messages.append(clean_msg)
        
    messages.append({"role": "user", "content": remove_emojis(user_message)})

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                settings.groq_api_url,
                headers={
                    "Authorization": f"Bearer {settings.groq_api_key}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": settings.groq_model,
                    "messages": messages,
                    "temperature": 0.7,
                    "max_tokens": 150,
                    "presence_penalty": 0.5,
		    "frequency_penalty": 0.5
                }
            )
            response.raise_for_status()
            data = response.json()
            
            raw_content = data["choices"][0]["message"]["content"]
            english_reply, translation = parse_piet_output(raw_content)
            
            if not english_reply:
                english_reply = "I'm sorry, I didn't catch that. Could you please repeat?"
                
            return {
                "piet_response": english_reply,
                "translation": translation
            }
            
    except Exception as e:
        return {
            "piet_response": f"Error connecting to PIET Cloud: {str(e)}",
            "translation": ""
        }

async def get_piet_response(user_message: str, history: list = None, session_id: str = "default-session") -> str:
    """Retorna apenas o texto da resposta do PIET em inglês (compatibilidade retroativa)."""
    payload = await get_piet_chat_payload(user_message, history, session_id)
    return payload["piet_response"]
