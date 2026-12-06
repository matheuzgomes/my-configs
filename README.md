# my-configs

Neovim (LazyVim) + herdr. Linux e macOS.

## Estrutura

```
my-configs/
├── nvim/             → ~/.config/nvim/
├── herdr/            → ~/.config/herdr/
├── tmux/             → ~/.tmux.conf (legado)
├── claude/           → ~/.claude/ (CLAUDE.md)
├── agents/           → ~/.agents/ (.skill-lock.json)
├── ai-memory/        → ~/.config/systemd/user/ (Linux)
├── claude-settings/  settings.base.json, merge-settings.sh, restore-skills.sh (não é pacote stow)
├── plugins/          harmless e quality-gates → ~/.claude/skills/<nome> (symlink da pasta, não é pacote stow)
├── bootstrap.sh
└── README.md
```

Gerenciado com [GNU Stow](https://www.gnu.org/software/stow/).

## Instalação

```bash
git clone https://github.com/matheuzgomes/my-configs ~/my-configs
cd ~/my-configs
chmod +x bootstrap.sh
./bootstrap.sh
```

O script detecta o SO e instala as dependências (nvim, herdr, rg, fd, fzf, stow, lazygit, jq), além de criar os symlinks. No Linux o neovim vem de um tarball oficial (>= 0.11.2, exigido pelo LazyVim) — o do apt é velho demais.

Depois, abra o `nvim` e deixe o Lazy instalar os plugins no primeiro boot.

## Atualizar

```bash
cd ~/my-configs
git pull
# symlinks já apontam pros arquivos novos, pronto
```

## Adicionar novo pacote

```bash
mkdir -p ~/my-configs/<nome>/.config/<nome>
mv ~/.config/<nome>/* ~/my-configs/<nome>/.config/<nome>/
cd ~/my-configs && stow <nome>
```

## Temas

- **pi-theme**: colorscheme escuro, acento teal, criado sob medida (`nvim/.config/nvim/colors/pi-theme.lua`)

## Claude Code

O `bootstrap.sh` pergunta se deve configurar o Claude Code (ai-memory e `~/.claude`). O que é versionado:

- `claude/.claude/`: `CLAUDE.md` com as preferências pessoais.
- `plugins/harmless/`: plugin com as regras de subagentes e de trabalho (`rules/`, injetadas no início de cada sessão), os hooks que as aplicam (`explore-model-effort.py`, `subagent-context-budget.sh`, `spoiler-before-pr.py`) e as skills `autopsy`, `grudge`, `homework`, `leash`, `receipts`, `sharpen` e `spoiler`, chamadas como `harmless:<skill>`. O bootstrap liga a pasta em `~/.claude/skills/harmless` e o Claude Code a carrega como `harmless@skills-dir`.
- `claude-settings/settings.base.json`: configurações base, com `$HOME` no lugar do caminho da máquina e sem `autoMode`.
- `ai-memory/`: drop-in `restart.conf` do serviço ai-memory (só Linux).
- `plugins/quality-gates/`: plugin de hooks que barra Python fora do padrão nas linhas alteradas (ruff, complexidade cognitiva, comentários, duplicatas, integridade de testes, nenhuma falha nova de teste e revisão de design no stop). O que os gates deixam passar fica num rastro por repositório, e o `gh pr create` só passa com esse bloco no corpo do PR. O bootstrap liga a pasta inteira em `~/.claude/skills/quality-gates`, e o Claude Code a carrega como `quality-gates@skills-dir`, direto do repo: editar aqui vale na próxima sessão. Para desligar, `"quality-gates@skills-dir": false` no settings (global ou do projeto); `QUALITY_GATES_REVIEW=off` desliga só a revisão de design, `QUALITY_GATES_ORCHESTRATION=off` tira o limite de 20 linhas de Python por turno no chat principal e `QUALITY_GATES_SERVER=off` faz cada evento rodar pelo `uv run`, sem o servidor residente. O [docs/runtime.md](docs/runtime.md) mostra como os hooks, o cliente em C e o servidor conversam, e o [docs/workflow.md](docs/workflow.md) mostra em que ordem as skills do harmless entram numa tarefa. As evals do harmless rodam sob demanda com `make -C plugins/harmless evals`; elas chamam o Claude de verdade e custam dinheiro.

Os hooks funcionam no Linux e no macOS.

Não é versionado: credenciais (`.credentials.json`), histórico, projetos, sessões, os dados do ai-memory em `~/.local/share/ai-memory` e o arquivo de unit que `ai-memory setup` gera.

### Por que o settings.json é gerado

O `~/.claude/settings.json` não é symlink. O `autoMode` só é lido das configurações do usuário, e ele pode ter dados privados que não devem ir para o repositório público. O arquivo privado fica em `~/.config/my-configs/claude.private.json` (ou no caminho de `CLAUDE_PRIVATE_SETTINGS`) e guarda só o que não pode ser público, por exemplo `{"autoMode": {...}}`. O `merge-settings.sh` junta três fontes, nesta ordem: o settings.json atual, o base e o privado. Valores do base e do privado ganham.

### Uso diário

```bash
./claude-settings/merge-settings.sh --check   # mostra a diferença entre o settings.json atual e o gerado
./claude-settings/merge-settings.sh           # mostra a diferença e pergunta antes de gravar (cria backup)
```

O `--check` sai com 0 quando o settings.json atual já é igual ao gerado e com 1 quando há diferença (o diff é impresso). Ele não grava nada.

Mudança feita pelo `/config` aparece no `--check`. Para mantê-la, copie a chave para `settings.base.json`. Chaves removidas do base continuam no arquivo vivo até serem removidas à mão.

Cada aplicação grava um backup em `~/.claude/settings.json.merge-bak-<epoch>`, e o script mantém só os 3 mais recentes. Os `settings.json.bak-*` de outras ferramentas não são tocados.

### Skills (npx skills)

O lock das skills globais (`~/.agents/.skill-lock.json`) fica no pacote `agents/` e é um symlink para o repo. Os comandos `npx skills add/remove/update -g` gravam por esse link, então uma skill nova aparece em `git diff` e entra no commit.

Para restaurar em uma máquina nova:

```bash
./claude-settings/restore-skills.sh            # reinstala as skills do lock
./claude-settings/restore-skills.sh --dry-run  # só mostra os comandos
```

As variáveis `SKILLS_CLI` (padrão `skills@1.8.1`) e `SKILLS_AGENTS` (padrão `claude-code codex`, aceita mais de um agente separado por espaço) mudam o CLI e os agentes usados. O `codex` entra por padrão porque, com um agente universal, o CLI guarda a cópia canônica em `~/.agents/skills` e liga `~/.claude/skills` a ela por symlink; só com `claude-code` ele copia direto para `~/.claude/skills`.

Limite: o lock tem um `lastSelectedAgents` global, mas não guarda os agentes de cada skill, então a restauração liga todas as skills aos agentes de `SKILLS_AGENTS`.

Depois de uma restauração, `git status` mostra o lock alterado (o CLI reescreve `installedAt` e `updatedAt`); faça commit ou `git checkout` nele. Uma skill que não existe mais na fonte aparece como falha no fim.

Fora do lock: as `ai-memory-*` (vêm do `ai-memory setup`) e as skills do plugin `harmless`.

Se `XDG_STATE_HOME` estiver definido, o CLI usa `$XDG_STATE_HOME/skills/.skill-lock.json` e não lê o symlink.

### Migração em máquina que já tem os arquivos

1. Faça commit do pacote antes. O `stow --adopt` sobrescreve as cópias do repo com os arquivos da máquina.
2. Adote os arquivos:

   ```bash
   stow --adopt --no-folding claude
   stow --adopt --no-folding agents
   stow --adopt --no-folding ai-memory   # só Linux
   ```

3. Veja o que mudou com `git status --short` e `git diff`. As diferenças são as versões antigas da máquina, trazidas pelo adopt (por exemplo, o CLAUDE.md sem a seção "Working preferences").
4. Restaure as versões do repo:

   ```bash
   git checkout -- claude/ agents/ ai-memory/
   ```

   Os symlinks passam a apontar para os arquivos do repo.

### Atualizar o ai-memory

```bash
ai-memory upgrade                    # confere o checksum e troca o binário e os hooks
ai-memory upgrade --version vX.Y.Z   # fixa uma versão
systemctl --user restart ai-memory
ai-memory backup                     # backup dos dados
```

Depois do `ai-memory upgrade`, rode `./claude-settings/merge-settings.sh --check`. O upgrade regrava os hooks e pode acrescentar cópias com caminho absoluto ao lado das que usam `$HOME`. Aplicar o merge remove essas cópias.
