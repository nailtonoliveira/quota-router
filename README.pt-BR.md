# Quota Router (`goat-router`)

[English](README.md) | **Português (BR)**

Um **plugin, política de orquestração e workflow em estágios multi-CLI** criado para reduzir drasticamente o consumo de cota/tokens de modelos de fronteira e preservar o *prompt cache* em agentes de código — com suporte nativo completo para **Google Antigravity (`agy`)** e adaptadores prontos para **Claude Code**, **OpenAI Codex CLI** e **OpenCode**.

---

## Por que usar o Quota Router?

Na maioria das sessões com agentes de código, 60–80% da cota de modelos mais caros (`Pro` / `Opus` / modelos de raciocínio) é desperdiçada com:
1. **Exploração sem limite** — jogar saídas gigantes de `grep` e leituras em massa na sessão principal, inflando o contexto e quebrando o *prompt cache*.
2. **Edições rotineiras em poucos arquivos** — usar o modelo mais caro para implementar tarefas simples.
3. **Loops de teste guiados por LLM** — gastar tokens apenas para rodar `pytest` / `npm test` e ler logs que passaram.

O **Quota Router** resolve isso em duas camadas:
- **Camada 1 — Política + Hook `PreToolUse`:** Mantém a sessão principal limpa e roteia automaticamente subagentes leves (exploração, busca de símbolos, triagem de logs) para modelos rápidos/baratos, respeitando sempre escalações explícitas para modelos de fronteira.
- **Camada 2 — Pipeline `goat-router`:** Orquestra `Search -> Plan -> Edit -> Test -> Escalate/Review` começando por modelos leves, com **cache pinning** entre Plan + Edit, **execução determinística de testes com zero tokens de LLM** e **escalação compacta** para o modelo de fronteira apenas em caso de falha ou alto risco.

---

## Arquitetura (Pipeline `goat-router`)

```mermaid
flowchart LR
    U[Tarefa + test_cmd] --> S["Fase 1: Search<br/>Tier Rápido (somente leitura)"]
    S -->|alto risco ou >6 arquivos| PP["Fase 2: Plan<br/>Tier Fronteira"]
    S -->|risco baixo/médio| PF["Fase 2: Plan<br/>Tier Balanceado (pinned)"]
    PP --> E["Fase 3: Edit<br/>Tier Balanceado (pinned)"]
    PF --> E
    E --> T["Fase 4: Test<br/>Shell Determinístico (0 tokens LLM)"]
    T -->|passou + diff| R["Fase 5: Sanity Review<br/>Tier Rápido (diff estático)"]
    T -->|falhou| ESC["Fase 5: Escalate<br/>Tier Fronteira (diff + erro compacto)"]
    ESC --> T2["Re-executar Test<br/>Shell Determinístico"]
```

---

## CLIs Suportadas

| CLI | Regras / Política | Skill `goat-router` | Hook `PreToolUse` | Pipeline Automatizado | Status |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Google Antigravity (`agy`)** | `rules/AGENTS.md` | Nativo (`run_workflow`) | `enforce_subagent_model.py` | `goat_pipeline.py` | Nativo completo |
| **Claude Code** | `CLAUDE.md` | Nativo (`Agent` + `Bash`) | `enforce_subagent_model.py` | Guiado pela skill | Pronto |
| **OpenAI Codex CLI** | `AGENTS.md` | `SKILL.md` portável | — | Guiado pela skill | Inicial |
| **OpenCode** | `AGENTS.md` | `SKILL.md` portável | — | Guiado pela skill | Inicial |

Contribuições para novas CLIs (Cursor, Windsurf, Aider, Cline, Gemini CLI, etc.) são muito bem-vindas — veja [docs/architecture.md](docs/architecture.md).

---

## Instalação Rápida

Clone o repositório e rode o `install.sh` para a(s) CLI(s) que você utiliza:

```bash
git clone https://github.com/nailtonoliveira/quota-router.git
cd quota-router
chmod +x install.sh

# Instalar para uma CLI específica
./install.sh --antigravity
./install.sh --claude-code
./install.sh --codex
./install.sh --opencode

# Ou instalar todos os adaptadores de uma vez
./install.sh --all

# Simular a instalação sem alterar nenhum arquivo
./install.sh --all --dry-run
```

> **Nota para Claude Code:** Após rodar `./install.sh --claude-code`, conecte o hook opcional `PreToolUse` no seu `~/.claude/settings.json` conforme explicado em [adapters/claude-code/README.md](adapters/claude-code/README.md).

---

## Exemplo de Uso (`goat-router`)

No **Antigravity (`agy`)**, basta pedir uma tarefa multi-etapas (ou mencionar a skill `goat-router`). O agente executa o `run_workflow` com o `goat_pipeline.py`:

```json
{
  "ScriptPath": "~/.gemini/config/plugins/quota-router/skills/goat-router/scripts/goat_pipeline.py",
  "Description": "GOAT pipeline: add rate limiter middleware",
  "Args": {
    "task": "Add token-bucket rate limiting middleware to src/api/server.py and unit tests.",
    "test_cmd": "pytest tests/test_rate_limit.py -q",
    "scope_hint": "src/api/, tests/",
    "complexity": "auto",
    "max_flash_retries": 0,
    "allow_edit": true,
    "run_diff_review": true
  }
}
```

No **Claude Code / Codex / OpenCode**, acione a skill `goat-router` passando a tarefa e o comando de teste; o agente segue exatamente o mesmo fluxo em 5 fases com roteamento por tier.

---

## Estrutura do Repositório

```text
quota-router/
├── core/                         # Política agnóstica de CLI e spec portável de Skill
│   ├── AGENTS.md
│   └── skills/goat-router/SKILL.md
├── adapters/
│   ├── antigravity/              # Plugin nativo completo para Antigravity
│   ├── claude-code/              # Adaptador Claude Code (CLAUDE.md + skill + hook PreToolUse)
│   ├── codex/                    # Adaptador inicial para OpenAI Codex CLI
│   └── opencode/                 # Adaptador inicial para OpenCode
├── tests/                        # Testes unitários dos hooks PreToolUse
├── docs/architecture.md          # Detalhes técnicos e guia para adicionar novas CLIs
└── install.sh                    # Instalador idempotente multi-CLI (suporta --dry-run)
```

---

## Executando os Testes

```bash
python3 -m unittest discover -s tests -v
```

---

## Licença

[MIT](LICENSE)
