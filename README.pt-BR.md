# Quota Router (`goat-router`)

[English](README.md) | **Português (BR)**

Um **plugin, política de orquestração e workflow em estágios multi-CLI** criado para reduzir o consumo desnecessário de tokens em modelos de fronteira e preservar o *prompt cache* em agentes de código — com suporte nativo completo para **Google Antigravity (`agy`)** e adaptadores prontos para **Claude Code**, **OpenAI Codex CLI** e **OpenCode**.

---

## Por que usar o Quota Router?

A orquestração em camada única desperdiça cota de modelos de fronteira (`Pro` / `Opus` / modelos de raciocínio) quando todas as fases usam o tier mais caro por padrão:
1. **Exploração sem limite** — jogar saídas gigantes de `grep` e leituras em massa na sessão principal, inflando o contexto e quebrando o *prompt cache*.
2. **Edições rotineiras em poucos arquivos** — usar o modelo mais caro para implementar tarefas simples.
3. **Loops de teste guiados por LLM** — gastar tokens apenas para rodar `pytest` / `npm test` e ler logs que passaram.

O **Quota Router** resolve isso em duas camadas:
- **Camada 1 — Política + Hook `PreToolUse`:** Mantém a sessão principal limpa e roteia automaticamente subagentes leves (exploração, busca de símbolos, triagem de logs) para modelos mais leves/rápidos, respeitando sempre escalações explícitas para modelos de fronteira e uma lista de bloqueio de segurança.
- **Camada 2 — Pipeline `goat-router`:** Orquestra `Search -> Plan -> Edit -> Test -> Escalate/Review` começando por modelos leves, com **cache pinning** entre Plan + Edit, **execução determinística de testes com zero tokens de LLM** e **escalação compacta** para o modelo de fronteira apenas em caso de falha ou alto risco.

---

## Benchmark (Modelado, N=12)

Para evitar afirmações sem comprovação, o Quota Router inclui um **benchmark modelado determinístico (N=12)** reproduzível em [docs/benchmarks/BENCHMARK-v0.1.md](docs/benchmarks/BENCHMARK-v0.1.md) (gerado a partir de perfis versionados de tarefas e tabela de preços datada de referência):

| Métrica | Baseline (Tudo no Heavy) | Quota Router | Redução Modelada |
| :--- | ---: | ---: | ---: |
| **Total de Tokens (N=12)** | 960,050 | 813,800 | 146,250 (15.2%) |
| **Custo Estimado (USD)** | $1.8629 | $0.5562 | $1.3067 (70.1%) |

Reproduza a tabela diretamente a partir da raiz do repositório (apenas biblioteca padrão do Python 3.10+):

```bash
python3 benchmarks/run_benchmark.py --markdown
```

> **Nota de Transparência:** Estes números vêm de um **benchmark modelado determinístico** com 12 tarefas versionadas (`docs/benchmarks/BENCHMARK-v0.1.md`), e **não** de telemetria de produção. A economia real de tokens e custo varia conforme o tamanho da base de código, a taxa de acerto de *prompt cache*, a frequência de retentativas e alterações de preço dos provedores.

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

## Início Rápido (<= 5 Minutos: Instalar -> Verificar -> Demo -> Desinstalar)

**Requisitos:** Bash e **Python >= 3.10** (apenas biblioteca padrão, zero dependências externas).

```bash
# 1. Clone e simule as alterações sem modificar nenhum arquivo
git clone https://github.com/nailtonoliveira/quota-router.git
cd quota-router
chmod +x install.sh
./install.sh --all --dry-run

# 2. Instale todos os adaptadores (ou escolha: --antigravity, --claude-code, --codex, --opencode)
./install.sh --all

# 3. Verifique arquivos instalados, blocos gerenciados e VERSION
./install.sh --check

# 4. Execute a suíte de testes local como demonstração rápida de verificação
python3 -m unittest discover -s tests -v

# 5. Desinstale de forma limpa e restaure arquivos anteriores a partir dos backups .bak
./install.sh --uninstall --all
```

> **Backups e Reversibilidade:** Antes de sobrescrever um destino existente ou adicionar um bloco de política gerenciado, o `install.sh` cria um backup `.bak` ao lado do arquivo original. Executar `./install.sh --uninstall --all` (ou informar uma flag de destino como `--antigravity`, `--claude-code`, `--codex` ou `--opencode`) remove os artefatos instalados, limpa os blocos gerenciados e restaura os backups `.bak` automaticamente.

> **Nota para Claude Code:** Após rodar `./install.sh --claude-code`, conecte o hook opcional `PreToolUse` no seu `~/.claude/settings.json` conforme explicado em [adapters/claude-code/README.md](adapters/claude-code/README.md).

---

## Demonstração

Exemplo de fluxo completo `instalar -> verificar -> desinstalar` no terminal:

```text
$ ./install.sh --all --dry-run
[dry-run] mkdir -p ~/.gemini/config/plugins/quota-router/rules ...
[dry-run] write VERSION (0.1.0) -> ~/.gemini/config/plugins/quota-router/VERSION
...

$ ./install.sh --all
Installing Antigravity plugin -> ~/.gemini/config/plugins/quota-router
  ✓ Antigravity plugin installed (v0.1.0).
Installing Claude Code adapter -> ~/.claude
  ✓ Claude Code skill, hook, and CLAUDE.md policy installed (v0.1.0).
Installing Codex CLI adapter -> ~/.codex
  ✓ Codex CLI skill and AGENTS.md policy installed (v0.1.0).
Installing OpenCode adapter -> ~/.config/opencode
  ✓ OpenCode skill and AGENTS.md policy installed (v0.1.0).

$ ./install.sh --check
Checking Quota Router installation (expected version: 0.1.0)...
  ✓ antigravity: installed (version 0.1.0)
  ✓ claude-code: installed (version 0.1.0)
  ✓ codex: installed (version 0.1.0)
  ✓ opencode: installed (version 0.1.0)

$ ./install.sh --uninstall --all
Uninstalling Antigravity plugin -> ~/.gemini/config/plugins/quota-router
  ✓ Antigravity plugin uninstalled.
...
```

> *Espaço reservado para gravação de demo: um asciinema / GIF deste fluxo será vinculado aqui para a release v0.1.0.*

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
    "allow_suggested_test_cmd": false,
    "scope_hint": "src/api/, tests/",
    "complexity": "auto",
    "max_flash_retries": 0,
    "allow_edit": true,
    "run_diff_review": true
  }
}
```

> **Nota de Segurança e Execução Opt-In:**
> - `test_cmd` executa um **único comando explícito** diretamente com `shell=False` (`shlex.split`), rejeitando operadores de shell sem aspas (`&&`, `||`, `;`, `|`, redirecionamentos ou substituição de comando).
> - `allow_suggested_test_cmd` tem valor padrão **`false`**, garantindo que comandos sugeridos por LLM nunca sejam executados sem consentimento explícito. Mesmo quando habilitado em repositórios confiáveis, comandos sugeridos passam por uma *allowlist* estrita de runners (`pytest`, `python3 -m unittest`, `npm test`, `vitest --run`, `go test`, `cargo test`), sem metacaracteres de shell, flags perigosas ou *path traversal* (`..`).

No **Claude Code / Codex / OpenCode**, acione a skill `goat-router` passando a tarefa e o comando de teste; o agente segue exatamente o mesmo fluxo em 5 fases com roteamento por tier.

---

## Quando NÃO usar

**Não** passe uma tarefa pelo pipeline `goat-router` quando:
- **Edições triviais de 1–2 linhas:** Uma edição direta em um único turno é mais rápida e barata do que abrir várias fases de pipeline.
- **Perguntas puras (Q&A) ou explicações somente leitura:** Nenhuma alteração de arquivo ou execução de teste é necessária.
- **Alterações sensíveis de segurança (`auth`, `crypto`, `payment`, `security`, `audit`):** **Não** execute essas tarefas pelo `goat-router` — o `goat_pipeline.py` não aplica lista de bloqueio de segurança e ainda executa Search no `flash_lite` e Edit no `flash` (apenas os hooks `PreToolUse` de subagentes aplicam a lista de bloqueio de segurança). Execute alterações críticas de segurança diretamente no tier de fronteira/pesado.
- **Tarefas sem verificação automatizada:** Sem um comando de teste, lint, typecheck ou build para validar o resultado, a Fase 4 não consegue comprovar a corretude de forma determinística.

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
├── tests/                        # Testes unitários dos hooks, pipeline, instalador e README
├── docs/architecture.md          # Detalhes técnicos e guia para adicionar novas CLIs
└── install.sh                    # Instalador idempotente e reversível (--dry-run, --check, --uninstall)
```

---

## Executando os Testes

```bash
python3 -m unittest discover -s tests -v
```

---

## Repositório Oficial vs. Forks

- **Repositório Canônico:** A fonte oficial do Quota Router é [`nailtonoliveira/quota-router`](https://github.com/nailtonoliveira/quota-router).
- **Licença MIT e Forks:** Forks e adaptações são bem-vindos sob a [Licença MIT](LICENSE). Forks de terceiros são independentes e não devem se apresentar como releases oficiais do projeto original.
- **Integridade das Releases:** Releases oficiais incluem um arquivo `VERSION` e somas de verificação `SHA256SUMS` para validar a integridade dos artefatos antes da instalação.

---

## Avisos Legais e Isenção de Responsabilidade

- **Aviso de Não Afiliação:** O Quota Router é um projeto open-source independente e **não é afiliado, endossado ou patrocinado por** **Google** (Antigravity / Gemini), **Anthropic** (Claude / Claude Code), **OpenAI** (Codex) ou **OpenCode**. Todos os nomes de produtos, logotipos e marcas registradas pertencem aos seus respectivos titulares e são citados apenas para indicar compatibilidade.
- **Isenção de Garantia ("As Is"):** Este software é fornecido **"NO ESTADO EM QUE SE ENCONTRA" ("AS IS")**, sem garantias de qualquer tipo, expressas ou implícitas, nos termos da [Licença MIT](LICENSE).
- **Responsabilidade e Termos dos Provedores:** Você é o único responsável por revisar comandos executados localmente e por cumprir os **Termos de Serviço**, limites de uso, limites de taxa e políticas de cobrança do seu provedor de IA. O Quota Router é uma ferramenta local de roteamento e fluxo de trabalho — ele não contorna limites contratuais nem realiza rotação automatizada de contas.
- **Privacidade e Rede:** O Quota Router opera com **zero telemetria** e **zero chamadas externas de rede**; todos os hooks, scripts e operações do instalador rodam localmente.

---

## Licença

[MIT](LICENSE)
