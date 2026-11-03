#!/usr/bin/env bash
# ==============================================================================
# PIET MVP - Script de Diagnóstico e Healthcheck
# ==============================================================================
set -e

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

echo "=================================================="
echo "         PIET MVP - DIAGNÓSTICO DO SISTEMA         "
echo "=================================================="

# 1. Checa Python e Virtualenv
if [ -f ".venv/bin/python" ]; then
    PYTHON_VER=$(.venv/bin/python --version)
    echo "✅ Python Virtualenv: OK ($PYTHON_VER)"
else
    echo "❌ Python Virtualenv: NÃO ENCONTRADO"
fi

# 2. Checa Ollama
if curl -s http://localhost:11434/api/tags > /dev/null 2>&1; then
    MODELS=$(curl -s http://localhost:11434/api/tags | grep -o '"name":"[^"]*"' | tr '\n' ' ')
    echo "✅ Ollama LLM Server: ONLINE (Modelos: $MODELS)"
else
    echo "❌ Ollama LLM Server: OFFLINE"
fi

# 3. Checa Piper TTS
TTS_MODEL="$HOME/piet-models/tts/en_US-lessac-medium.onnx"
if [ -f "$TTS_MODEL" ] && [ -x ".venv/bin/piper" ]; then
    echo "✅ Piper TTS: OK (Modelo: $(basename "$TTS_MODEL"))"
else
    echo "⚠️  Piper TTS: Incompleto (Verifique .venv/bin/piper e $TTS_MODEL)"
fi

# 4. Checa Faster-Whisper
if .venv/bin/python -c "import faster_whisper" > /dev/null 2>&1; then
    echo "✅ Faster-Whisper STT: OK (biblioteca instalada)"
else
    echo "❌ Faster-Whisper STT: NÃO ENCONTRADO"
fi

# 5. Checa Banco de Dados SQLite
DB_PATH="$PROJECT_ROOT/backend/storage/piet.db"
if [ -f "$DB_PATH" ]; then
    TOTAL_EVENTS=$(.venv/bin/python -c "
import sqlite3
con = sqlite3.connect('$DB_PATH')
cur = con.cursor()
try:
    cur.execute('SELECT COUNT(*) FROM pedagogical_memory')
    print(cur.fetchone()[0])
except Exception:
    print('0')
")
    echo "✅ Banco SQLite (Memória Pedagógica): OK ($TOTAL_EVENTS eventos registrados)"
else
    echo "⚠️  Banco SQLite: Não criado ainda (será criado na primeira inicialização)"
fi

# 6. Executa Teste Rápido de Síntese e Transcrição
echo "--------------------------------------------------"
echo "Testando pipeline de áudio local..."
.venv/bin/python -c "
import asyncio, sys
from pathlib import Path
sys.path.insert(0, 'backend')
from app.services.audio_service import synthesize_speech, transcribe_audio

async def run_pipeline():
    path = await synthesize_speech('PIET system is fully functional.')
    print('  [TTS] Áudio sintetizado com sucesso:', Path(path).name)
    with open(path, 'rb') as f:
        text = await transcribe_audio(f.read(), suffix='.wav')
    print('  [STT] Transcrição do áudio:', text)

asyncio.run(run_pipeline())
"

echo "=================================================="
echo "         DIAGNÓSTICO CONCLUÍDO COM SUCESSO        "
echo "=================================================="
