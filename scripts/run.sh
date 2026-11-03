#!/usr/bin/env bash
# ==============================================================================
# PIET MVP - Script de Inicialização da Aplicação
# ==============================================================================
set -e

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

echo "=================================================="
echo "   Iniciando PIET (Personal Interactive English Teacher)   "
echo "=================================================="

# 1. Verifica ambiente virtual
if [ ! -d ".venv" ]; then
    echo "❌ Ambiente virtual .venv não encontrado em $PROJECT_ROOT"
    exit 1
fi

source .venv/bin/activate

# 2. Verifica se o Ollama está rodando
if ! curl -s http://localhost:11434/api/tags > /dev/null 2>&1; then
    echo "⚠️  Ollama não está respondendo em http://localhost:11434."
    echo "Iniciando Ollama..."
    if command -v systemctl > /dev/null 2>&1; then
        sudo systemctl start ollama || systemctl start ollama || ollama serve > /dev/null 2>&1 &
    else
        ollama serve > /dev/null 2>&1 &
    fi
    sleep 3
fi

# 3. Verifica modelo do Piper TTS
TTS_MODEL="$HOME/piet-models/tts/en_US-lessac-medium.onnx"
if [ ! -f "$TTS_MODEL" ]; then
    echo "⚠️  Aviso: Modelo TTS não encontrado em $TTS_MODEL"
else
    echo "✅ Modelo TTS Piper verificado."
fi

# 4. Inicia Uvicorn
echo "🚀 Iniciando servidor Uvicorn em http://127.0.0.1:8000 ..."
echo "Acesse http://127.0.0.1:8000 no navegador para interagir com o PIET."
echo "Pressione Ctrl+C para encerrar."
echo "=================================================="

cd backend
export PYTHONPATH="."
exec ../.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
