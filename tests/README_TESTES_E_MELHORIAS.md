# Estratégia de Testes e Melhorias — PIET MVP

> **Escopo:** este documento acompanha a suíte de testes adicionada em `tests/`.
> **Nenhum arquivo de produção (`backend/`, `scripts/`) foi alterado.**
> Toda a isolation é feita via `tests/conftest.py` (banco SQLite em RAM + stubs).

---

## 1. Visão geral da suíte

| Arquivo | Tipo | O que cobre | Depende de serviços externos? |
|---|---|---|---|
| `tests/test_chat_service_unit.py` | **Unitário** | `remove_emojis`, `parse_piet_output`, montagem do payload Groq (dedupe de histórico, corte em 6 mensagens, injeção de memória, parâmetros), fallbacks e erro gracioso | ❌ (Groq mockado) |
| `tests/test_help_service_unit.py` | **Unitário** | Parsing robusto do JSON do Ollama (markdown, lista nua, chaves alternativas, item único), complemento até 3 sugestões (RN05), filtro de itens inválidos, degradação para fallback pool | ❌ (Ollama mockado) |
| `tests/test_memory_ollama_unit.py` | **Unitário** | Eventos por sessão, resumo pedagógico com "ADAPTAÇÃO RECOMENDADA", peso 0.5 dos silêncios e níveis do score de autonomia (Seção 07); health do Ollama online/offline/modelo ausente | ❌ |
| `tests/test_audio_service_unit.py` | **Unitário** | Resolução segura do binário Piper (colisão com `/usr/bin/piper` GNOME), TTS (sucesso/falha/texto só-emojis → `...`), STT (junção de segmentos, saída vazia), rotas `/api/tts` e `/api/stt` com serviços mockados | ❌ (subprocess/Whisper mockados) |
| `tests/test_api_contracts.py` | **Integração/API** | Contratos REST reais: `/api/health`, `/api/ollama/health`, `/api/chat` (tópico RF01, anti-duplicidade, limite 100 chars, validação 422), `/api/help`, `/api/memory/*` | ❌ |
| `tests/test_user_flows.py` | **Testes de usuário (UC01–UC05)** | Jornadas completas do aluno: abertura com tema livre, andaime pedagógico ponta-a-ponta, ciclo silêncio→pensando→ajuda, modal de memória, e verificação do HTML/JS entregue (elementos, sanitização, timeouts 5s/10s coerentes com `config.py`, rotas chamadas pelo frontend existem no backend) | ❌ |
| `tests/conftest.py` | Infraestrutura | Banco em memória isolado por teste, stub de `faster_whisper`, limpeza automática (`autouse`) | — |
| `pytest.ini` | Infraestrutura | `asyncio_mode=auto`, `pythonpath=backend`, `testpaths=tests` | — |
| `tests/requirements-test.txt` | Infraestrutura | Dependências mínimas para rodar a suíte em CI sem hardware | — |

### Como executar

```bash
pip install -r tests/requirements-test.txt
python -m pytest tests/                      # suíte completa
python -m pytest tests/test_chat_service_unit.py tests/test_help_service_unit.py \
    tests/test_memory_ollama_unit.py tests/test_audio_service_unit.py \
    tests/test_api_contracts.py tests/test_user_flows.py   # apenas os novos
```

**Resultado atual:** os **87 novos testes passam** em <2s, sem Ollama, Groq, Piper ou Whisper.

---

## 2. Testes de usuário — rastreabilidade com o Blueprint

| Caso de uso | Teste | Regras validadas |
|---|---|---|
| UC01 – Conversa livre | `test_uc01_student_opens_free_topic_flow`, `test_uc01_student_writes_in_portuguese_gets_translation_prompt` | RN01, RF01, RF10 (tradução indissociável), regra 7 do prompt (aluno em PT recebe padrão de tradução) |
| UC02 – Andaime pedagógico | `test_uc02_student_uses_help_scaffold_end_to_end` | RF06–RF08, RN05 (exatamente 3 opções), RN06 (en+pt), registro de `help_chosen` no resumo |
| UC03 – Intervenção de silêncio | `test_uc03_silence_and_thinking_events_feed_intervention`, `test_uc03_timing_rules_are_configurable_via_settings` | RN03 (5s), RN04 (+10s) — inclusive a **coerência entre os hardcoded `setTimeout` do frontend e `settings` do backend** |
| UC04 – Perfil evolutivo | `test_uc04_memory_modal_data_contract` | Seção 07 (autonomia), recomendação de adaptação por padrão de ajuda |
| UC05 – Interface | 5 testes `test_uc05_*` | Contrato JS↔API (todo `fetch()` aponta para rota existente), sessão persistente, zero emojis na renderização |

---

## 3. Resultados e achados (com evidências)

### 🔴 A. Suíte legada falha fora do ambiente-alvo (6 falhas)
Os testes originais exigem Ollama online, chave Groq válida, Piper instalado e modelo Whisper — não são executáveis em CI:

```
FAILED tests/test_api_health.py::test_ollama_health          (Ollama offline)
FAILED tests/test_audio_service.py::test_synthesize_and_transcribe_audio (piper ausente)
FAILED tests/test_audio_service.py::test_tts_api_endpoint     (500 != 200)
FAILED tests/test_audio_service.py::test_stt_api_endpoint     (FileNotFoundError)
FAILED tests/test_blueprint_rules.py::test_rn01_rf01_free_topic_opening (sem LLM)
FAILED tests/test_chat_service.py::test_piet_response_structure        (sem Groq key)
```

A suíte nova cobre as mesmas regras de negócio com mocks e passa sempre.

### 🟠 B. Bug funcional detectado pelos testes (não corrigido, conforme instrução)
**Frontend grava `silence_detected`, mas o backend só conta `silence_thinking`/`silence_timeout` no score de autonomia** (`memory_service.get_autonomy_stats`). Consequência: o evento de silêncio gerado automaticamente após 5s (RN03) **nunca reduz o score de autonomia** — a métrica da Seção 07 fica inflada. Evidência: `index.html` envia `event_type: 'silence_detected'`; a tupla em `get_autonomy_stats` não o inclui.

### 🟡 C. Fragilidades observadas
1. **Erro cru exposto ao aluno**: quando o Groq falha, `/api/chat` retorna `"Error connecting to PIET Cloud: ..."` como resposta pedagógica (visto nos testes de API). Vaza detalhes técnicos e quebra a imersão.
2. **Chave vazia gera header inválido**: `Authorization: Bearer ` (sem key) produz `Illegal header value` no httpx — comportamento inconsistente vs. um 401 claro.
3. **Arquivos WAV acumulam** em `backend/storage/audio/` sem limpeza (cada turno de fala gera um novo; `transcribe_audio` limpa temporários, mas o TTS não).
4. **`datetime.utcnow()` deprecated** (67 warnings na suíte completa) — removerá compatibilidade em Python futuro.
5. **Prompt injeta contexto do aluno sem sanitização** — content do evento vai direto ao system prompt (risco baixo local, mas prompt injection se houver dados não confiáveis).
6. **`history` mutável default** em `ChatRequest(history: Optional[List[Message]] = [])` — Pydantic v2 trata bem, mas o type correto seria `Field(default_factory=list)`; `Optional` sem `None` é redundante.
7. **`init_db()` executa em import** de `app.main`, criando `backend/storage/piet.db` mesmo em contextos de teste/import — é por isso que o `conftest.py` precisa redirecionar o engine *antes* do import.
8. **Falta `__init__.py`/marker de pacotes e CI config**; `requirements.txt` não fixa versões (build não-reprodutível) e omite `piper-tts` e `faster-whisper` (instalados manualmente).

---

## 4. Melhorias propostas (por prioridade)

### P1 — Corretude
1. **Alinhar vocabulário de eventos**: incluir `"silence_detected"` na tupla de silêncios de `get_autonomy_stats` **ou** mudar o frontend para enviar `silence_timeout` (hoje o nome diverge e a RN03 fica invisível na métrica).
2. **Tratar falha do Groq com UX pedagógica**: retornar mensagem amigável ("I'm having trouble connecting...") e logar o erro no servidor, em vez de expor `str(e)` ao aluno; validar `groq_api_key` no startup (`Settings` com `@model_validator`).
3. **Fixar dependências** (`fastapi==x.y.z`, etc.) e adicionar `piper-tts`/`faster-whisper` ao `requirements.txt`.

### P2 — Confiabilidade / higiene
4. **Garbage collection de áudio**: apagar WAVs antigos (ex.: `BackgroundTask` após envio ou cron >24h) em `storage/audio/`.
5. **Substituir `datetime.utcnow()` por `datetime.now(timezone.utc)`** e migrar `class Config` → `model_config = SettingsConfigDict(...)` (elimina os dois deprecation warnings).
6. **Tornar os tempos configuráveis de verdade**: o frontend usa 5000/10000 ms hardcoded; servir `GET /api/config` (ou embutir no HTML) para que `settings.silence_timeout_seconds`/`thinking_extension_seconds` sejam a única fonte de verdade (hoje há duas).
7. **Mover `init_db()` para o lifespan do FastAPI** (`@asynccontextmanager`), evitando efeitos colaterais no import.

### P3 — Qualidade / DX
8. **CI (GitHub Actions)**: `pip install -r requirements.txt -r tests/requirements-test.txt && pytest` — a suíte nova já é 100% determinística e não precisa de GPU/serviços.
9. **Marcar os testes legados** que exigem infraestrutura real com `@pytest.mark.integration` e rodar por padrão apenas `not integration` (não altera a lógica deles, só o seletor).
10. **Cobertura**: adicionar `pytest-cov` com meta ≥85% nos serviços (a suíte nova já exerce todos os ramos de erro dos 4 serviços).
11. **E2E real (Playwright)**: os `test_user_flows.py` validam contrato HTML↔API estaticamente; um teste Playwright com microfone simulado fecharia a lacuna de RF09 (gravação webm → STT) em navegador real.
12. **Segurança**: sanitizar conteúdo de eventos antes de injetar no system prompt (delimitar com tags e escapar `[PT:`/colchetes) e aplicar rate-limit simples em `/api/chat`.

---

## 5. Resumo da entrega

- ✅ **87 testes unitários** (serviços chat/help/memory/ollama/audio + contratos de API), todos com mocks — rápidos, determinísticos, sem serviços externos.
- ✅ **10 testes de usuário** mapeados às UCs/RNs do Blueprint, incluindo validação do frontend estático contra o backend.
- ✅ Isolamento de banco e stubs em `conftest.py` — **zero alterações em `backend/` ou `scripts/`** (confirmado por `git status`: apenas arquivos novos em `tests/` + `pytest.ini`).
- ✅ 1 bug funcional documentado (evento `silence_detected` ignorado pela métrica de autonomia) + 12 melhorias priorizadas.
