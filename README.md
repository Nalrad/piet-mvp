# PIET — Personal Interactive English Teacher 🎓

> **MVP local de um professor particular de inglês com IA**, projetado para alunos brasileiros iniciantes (níveis A1/A2). O PIET mantém conversas curtas, naturais e sem jargão pedagógico, combinando um LLM na nuvem para o diálogo principal com modelos de IA **100% locais** para voz (TTS/STT) e sugestões de ajuda.

---

## 📖 Do que se trata a aplicação

O **PIET** é uma aplicação web full-stack (backend em **FastAPI** + frontend estático em HTML/CSS/JS servido pelo próprio backend) implementada a partir do blueprint de regras de negócio descrito em [`blueprint-piet.pdf`](blueprint-piet.pdf). A ideia central: um aluno conversa em inglês (ou português) com um "professor" de IA que:

- **Responde sempre em inglês**, com no máximo 2 frases e exatamente 1 pergunta por vez, adaptando-se ao tema escolhido livremente pelo aluno (**sem currículo fixo** — RN01);
- **Traduz automaticamente**: se o aluno escreve/fala em português, o PIET reconhece, fornece a tradução em inglês e pede que ele repita; cada resposta também traz a tradução em português embutida (`[PT: ...]`);
- **Oferece andaime pedagógico**: quando o aluno trava, pode pedir ajuda e recebe **3 sugestões prontas de resposta** (inglês + português), geradas por um modelo local via **Ollama**;
- **Conversação por voz**: fala as respostas em áudio sintetizado com **Piper TTS** e entende o aluno por microfone usando transcrição com **Faster-Whisper (STT)**;
- **Possui memória pedagógica**: cada sessão registra eventos (tópicos, dificuldades, pedidos de ajuda, silêncios) em um banco **SQLite**. Esse histórico alimenta o contexto dado ao LLM e gera métricas de **autonomia do aluno** (score 0–100, conforme Seção 07 do blueprint).

### Arquitetura

```
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI: rotas /, /api/health, /api/chat, estáticos
│   │   ├── config.py            # Settings via variáveis de ambiente / .env
│   │   ├── api/                 # Roteiros: audio (TTS/STT), help, memory
│   │   ├── services/            # chat (Groq), ollama, help (Ollama), audio (Piper/Whisper), memory (SQLite/SQLAlchemy)
│   │   └── static/index.html    # Interface web (chat + voz + painel de autonomia)
│   └── storage/                 # Criado em runtime: piet.db e áudios .wav
├── scripts/
│   ├── run.sh                   # Inicializa venv, Ollama e servidor Uvicorn
│   └── healthcheck.sh           # Diagnóstico completo do ambiente
├── tests/                       # Testes pytest (saúde da API, áudio, memória, chat, regras do blueprint)
└── blueprint-piet.pdf/.odt      # Documento de design/regras de negócio
```

### Principais endpoints da API

| Método | Rota | Descrição |
|--------|------|-----------|
| GET  | `/` | Interface web do PIET |
| GET  | `/api/health` | Saúde do serviço |
| GET  | `/api/ollama/health` | Verifica Ollama e disponibilidade do modelo |
| POST | `/api/chat` | Conversa com o PIET (retorna resposta em inglês + tradução PT) |
| POST | `/api/tts` | Síntese de voz (Piper) — retorna `.wav` |
| POST | `/api/stt` | Transcrição de áudio enviado (Faster-Whisper) |
| POST | `/api/help` | Gera 3 sugestões de resposta para o aluno travado |
| POST | `/api/memory/event` | Registra evento pedagógico na sessão |
| GET  | `/api/memory/events/{session_id}` | Lista eventos da sessão |
| GET  | `/api/memory/summary/{session_id}` | Resumo pedagógico |
| GET  | `/api/memory/autonomy/{session_id}` | Índice/nível de autonomia do aluno |
| GET  | `/api/memory/topics/{session_id}` | Tópicos de interesse do aluno |

---

## 🛠️ Recursos necessários (pré-requisitos)

### Hardware
- Máquina com **Linux ou macOS** (os scripts usam bash) com Python 3.10+;
- CPU moderna é suficiente (os modelos locais rodam em CPU com quantização int8). GPU não é obrigatória, mas acelera o Whisper.

### Software
1. **Python 3.10+** (com suporte a `venv`);
2. **Git**;
3. **curl** (usado pelos scripts de inicialização/diagnóstico);
4. **[Ollama](https://ollama.com/)** instalado e rodando em `http://localhost:11434`, com o modelo configurado (padrão: `gemma2:2b`) baixado;
5. **Chave de API do Groq** (gratuita em [console.groq.com](https://console.groq.com)) — usada para o LLM principal do chat (padrão: `openai/gpt-oss-20b`);
6. **Piper TTS** (instalado dentro do virtualenv via pacote `piper-tts`) + modelo de voz `en_US-lessac-medium.onnx`;
7. Navegador moderno com permissão de **microfone** (para o modo de conversa por voz).

### Bibliotecas Python
Listadas em [`backend/requirements.txt`](backend/requirements.txt):
`fastapi`, `uvicorn[standard]`, `httpx`, `python-multipart`, `pydantic-settings`, `aiofiles`, `sqlalchemy` — além de `faster-whisper` (STT), `piper-tts` (TTS) e `pytest`/`pytest-asyncio` para os testes.

---

## 🚀 Instalação

### 1. Fazer o download do projeto

Clone o repositório:

```bash
git clone https://github.com/<seu-usuario>/piet-mvp.git
cd piet-mvp
```

(Alternativa: baixe o ZIP pela página do GitHub em **Code → Download ZIP** e extraia.)

### 2. Criar e ativar o ambiente virtual

O script `scripts/run.sh` espera um virtualenv chamado **`.venv`** na raiz do projeto:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Instalar as dependências

```bash
pip install -r backend/requirements.txt
pip install faster-whisper piper-tts        # pipeline de áudio local
pip install pytest pytest-asyncio           # apenas para rodar os testes
```

### 4. Instalar e preparar o Ollama

```bash
# Instale o Ollama (https://ollama.com/download) e então:
ollama pull gemma2:2b
ollama serve   # normalmente já roda como serviço/systemd
```

### 5. Baixar o modelo de voz do Piper (TTS)

```bash
mkdir -p ~/piet-models/tts
cd ~/piet-models/tts
wget https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx
wget https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx.json
```

### 6. Configurar variáveis de ambiente

Crie um arquivo **`.env`** na raiz do projeto (ele é ignorado pelo Git):

```dotenv
GROQ_API_KEY=sua_chave_aqui
GROQ_MODEL=openai/gpt-oss-20b
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=gemma2:2b
SILENCE_TIMEOUT_SECONDS=5
THINKING_EXTENSION_SECONDS=10
```

Todas as chaves têm valores padrão em `backend/app/config.py`; apenas `GROQ_API_KEY` é realmente necessária para o chat funcionar.

---

## ▶️ Como usar

### Iniciar a aplicação

```bash
bash scripts/run.sh
```

O script ativa o `.venv`, garante que o Ollama está rodando, verifica o modelo TTS e sobe o servidor Uvicorn. Depois acesse:

```
http://127.0.0.1:8000
```

na interface web você pode:
- **Digitar** mensagens em inglês ou português e receber a resposta do PIET + tradução;
- **Ativar o áudio** para ouvir as respostas (TTS) e **falar pelo microfone** (STT);
- Clicar em **"Help"** quando travar, para receber 3 sugestões de resposta;
- Acompanhar o **painel de autonomia/resumo pedagógico** da sessão.

Para iniciar manualmente (sem o script):

```bash
source .venv/bin/activate
cd backend
PYTHONPATH=. uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

### Verificar o ambiente (diagnóstico)

```bash
bash scripts/healthcheck.sh
```

Checa virtualenv, Ollama, Piper TTS, Faster-Whisper, banco SQLite e testa o pipeline completo de áudio (sintetiza uma frase e a transcreve de volta).

### Rodar os testes

Com o Ollama rodando e a chave do Groq configurada:

```bash
source .venv/bin/activate
pytest tests/ -v
```

Os testes cobrem a saúde da API, o pipeline de áudio, a memória pedagógica, o chat e as regras de negócio do blueprint (RN01–RN05).

---

## 📌 Observações importantes

- **Privacidade**: todo o processamento de voz (TTS/STT) e as sugestões de ajuda acontecem **localmente**; apenas o texto do chat principal é enviado ao Groq. Os dados de memória ficam em SQLite local (`backend/storage/piet.db`).
- **Dados de runtime**: áudios gerados e o banco de dados são ignorados pelo Git (ver `.gitignore`) e criados automaticamente na primeira execução.
- **Modelos customizáveis**: troque `OLLAMA_MODEL` e `GROQ_MODEL` no `.env` conforme sua preferência/hardware.
- **Emojis são removidos** rigorosamente de todas as entradas/saídas (regra de negócio do blueprint).

---

## 📄 Licença / Blueprint

O design completo (regras de negócio, fluxos pedagógicos e métricas) está documentado em [`blueprint-piet.pdf`](blueprint-piet.pdf). Este repositório contém o MVP de referência dessa especificação.
