import logging
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger("piet")

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Configurações centrais do PIET MVP.

    NOTA DE ARQUITETURA (nov/2026): o PIET foi projetado inicialmente para
    rodar 100% local com Ollama. Como os recursos de hardware disponíveis não
    suportavam a latência e a qualidade exigidas pelo app, optou-se por explorar
    modelos que conectam à rede: o chat principal migrou para a API do Groq
    (OpenAI-compatible). O Ollama permanece como provedor LOCAL do andaime
    pedagógico (/api/help) e pode assumir também o chat quando
    `chat_provider="ollama"` for configurado (modo offline/local).
    """

    # Configurações da aplicação
    app_name: str = "PIET MVP"
    debug: bool = True

    # Provedor do chat principal: "groq" (nuvem, padrão) ou "ollama" (local)
    chat_provider: str = "groq"

    # Configurações do Groq (IA na Nuvem)
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-20b"
    groq_api_url: str = "https://api.groq.com/openai/v1/chat/completions"

    # Configurações do Ollama (IA local)
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "gemma2:2b"

    # Configurações de timing (regras de negócio do Blueprint, calibradas em
    # nov/2026 após observação real de uso: alunos precisavam de mais tempo).
    # RN03 (ciclo de silêncio): 5s -> 10s | RN04 ("Estou pensando"): 10s -> 15s
    # Fonte única de verdade: o frontend obtém estes valores via GET /api/config
    silence_timeout_seconds: int = 10
    thinking_extension_seconds: int = 15

    # Calibração de temperatura dos agentes de IA (nov/2026): chat acima de 0.5
    # para variar vocabulário/estrutura e evitar repetição de frases; andaime
    # pedagógico permanece baixo (0.3), pois precisa de saída JSON estável.
    chat_temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    help_temperature: float = Field(default=0.3, ge=0.0, le=2.0)

    # Configurações de áudio
    tts_enabled: bool = False
    stt_enabled: bool = False
    audio_dir: Path = BACKEND_DIR / "storage" / "audio"
    audio_retention_hours: int = 24  # GC: WAVs mais antigos que isso são removidos

    # Higiene de memória pedagógica: tamanho máximo do contexto enviado ao LLM
    memory_context_max_chars: int = 2000

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @field_validator("chat_provider")
    @classmethod
    def _validate_chat_provider(cls, v: str) -> str:
        allowed = {"groq", "ollama"}
        if v.lower() not in allowed:
            raise ValueError(f"chat_provider deve ser um de {sorted(allowed)}")
        return v.lower()

    @field_validator("chat_temperature")
    @classmethod
    def _validate_chat_temperature(cls, v: float) -> float:
        """Calibração (nov/2026): o chat exige temperatura ACIMA de 0.5.

        Abaixo disso o modelo fica determinístico demais e repete as mesmas
        frases/perguntas ao aluno — exatamente o que a Regra 6 do prompt proíbe.
        """
        if v <= 0.5:
            raise ValueError(
                "chat_temperature deve ser MAIOR que 0.5 para evitar repetição "
                "de frases do PIET."
            )
        return v


settings = Settings()

if settings.chat_provider == "groq" and not settings.groq_api_key:
    logger.warning(
        "[PIET] GROQ_API_KEY ausente: o chat em nuvem usará fallback pedagógico "
        "até que a chave seja configurada no .env "
        "(ou defina CHAT_PROVIDER=ollama para modo local)."
    )
