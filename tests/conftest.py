"""
Configuração compartilhada dos testes do PIET MVP.

IMPORTANTE: este arquivo NÃO altera o código de produção. Ele apenas isola o
ambiente de teste:
  1. Redireciona o banco SQLite para um arquivo temporário (memória RAM),
     impedindo que os testes poluem `backend/storage/piet.db`.
  2. Injeta stubs para dependências externas pesadas/indisponíveis no CI
     (faster_whisper e diretório de modelos Piper), permitindo importar a
     aplicação sem subir Ollama/Groq reais.
"""
import sys
import types
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(BACKEND_DIR))

# ---------------------------------------------------------------------------
# 1. Banco de dados isolado em memória (antes de importar qualquer módulo app)
# ---------------------------------------------------------------------------
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

import app.services.memory_service as memory_service  # noqa: E402

test_engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,  # mesma conexão para todo o teste (banco em RAM)
)
memory_service.engine = test_engine
memory_service.SessionLocal = sessionmaker(
    autocommit=False, autoflush=False, bind=test_engine
)
memory_service.Base.metadata.create_all(bind=test_engine)


# ---------------------------------------------------------------------------
# 2. Stub para faster_whisper (apenas se a lib real não estiver instalada)
# ---------------------------------------------------------------------------
if "faster_whisper" not in sys.modules:
    try:
        import faster_whisper  # noqa: F401
    except ImportError:

        class _FakeSegment:
            text = "fake transcription"

        class _FakeWhisperModel:
            def __init__(self, *args, **kwargs):
                pass

            def transcribe(self, *args, **kwargs):
                return iter([_FakeSegment()]), {}

        class _FakeFasterWhisperModule:
            WhisperModel = _FakeWhisperModel

        fw = _FakeFasterWhisperModule()
        fw.__name__ = "faster_whisper"
        fw.__file__ = "stub"
        fw.__spec__ = types.ModuleType("faster_whisper")
        sys.modules["faster_whisper"] = fw


@pytest.fixture(autouse=True)
def clean_db():
    """Limpa a tabela de memória antes de cada teste (isolamento total)."""
    memory_service.Base.metadata.drop_all(bind=test_engine)
    memory_service.Base.metadata.create_all(bind=test_engine)
    yield
