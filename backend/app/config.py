from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    """Configurações centrais do PIET MVP"""
    
    # Configurações da aplicação
    app_name: str = "PIET MVP"
    debug: bool = True
    
    # Configurações do Groq (IA na Nuvem)
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-20b"
    groq_api_url: str = "https://api.groq.com/openai/v1/chat/completions"
    
    # Configurações do Ollama (IA local)
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "gemma2:2b"
    
    # Configurações de timing (baseado nas regras de negócio do Blueprint)
    silence_timeout_seconds: int = 5
    thinking_extension_seconds: int = 10
    
    # Configurações de áudio
    tts_enabled: bool = False
    stt_enabled: bool = False
    
    class Config:
        env_file = ".env"
        case_sensitive = False


settings = Settings()
