# Como os plugins rodam na sua máquina

## Visão geral

O Claude Code chama um comando de hook a cada evento: antes de uma ferramenta, depois dela e no fim do turno. Ele manda o evento em JSON pelo stdin e lê a resposta, também em JSON, do stdout.

- O **harmless** responde com scripts curtos: um `cat` das regras no início da sessão, um script Python que confere chamadas de Explore, outro que confere `gh pr create` e `gh pr edit`, e um script bash que confere o contexto dos subagentes.
- O **quality-gates** responde com código Python. Subir o Python e importar os módulos a cada evento custa centenas de milissegundos, então o plugin mantém um servidor residente. Os hooks falam com ele por um socket Unix, através de um cliente em C.

## O caminho de um evento do quality-gates

```mermaid
sequenceDiagram
    participant CC as Claude Code
    participant H as bin/hook
    participant C as qg-client
    participant S as servidor
    participant U as uv run hook.py

    CC->>H: evento, JSON no stdin
    alt cliente compilado existe
        H->>C: exec qg-client socket evento -- fallback
        C->>S: evento, cwd, ambiente e JSON pelo socket
        alt servidor responde
            S->>S: hook.respond numa thread
            S-->>C: status e resposta JSON
            C-->>CC: resposta no stdout
        else sem servidor ou sem resposta
            C->>U: roda o fallback com o mesmo stdin
            U-->>CC: resposta no stdout
            U->>S: sobe o servidor em segundo plano
        end
    else sem cliente ou sem pasta de dados
        H->>U: exec uv run hook.py evento
        U-->>CC: resposta no stdout
        U->>S: sobe o servidor em segundo plano
    end
```

1. Todo hook do `hooks/hooks.json` chama `bin/hook <evento>`.
2. O `bin/hook` resolve a raiz do plugin (`pwd -P`) e calcula a chave dela: os 16 primeiros caracteres do sha256 do caminho. Se existir `$CLAUDE_PLUGIN_DATA/runtime/<chave>/qg-client`, ele dá `exec` no cliente. Caso contrário, dá `exec` em `uv run hook.py`.
3. O `qg-client` lê o stdin inteiro e manda ao socket quatro seções: evento, diretório atual, ambiente e payload. Cada seção leva 4 bytes de tamanho em big-endian e depois os seus bytes. A resposta é um byte de status seguido do JSON.
4. Se o cliente não consegue conectar, ou se o servidor fecha sem responder, ele roda o fallback (`uv run hook.py <evento>`) com o mesmo stdin. A resposta sai igual, só que mais lenta.
5. O `hook.py`, rodando pelo fallback, responde ao evento e depois chama `server.ensure_running`. Essa função testa o socket e, se ninguém atende, sobe `python -m quality_gates.server` numa sessão própria, desligado do terminal. O próximo evento já encontra o servidor.

## O servidor

- **Quem constrói o cliente.** O evento `session-start` compila `client/qg-client.c` com `cc` para dentro da pasta de runtime. A compilação só se repete quando o fonte muda, o que o `qg-client.sha` registra.
- **Um servidor por raiz.** Cada raiz do plugin tem a sua pasta `runtime/<chave>/`, com o socket `qg.sock` e o lock `qg-server.lock`. O servidor segura o lock com `flock`: um segundo servidor da mesma raiz encontra o lock ocupado e sai na hora. Versões diferentes do plugin, instaladas em pastas diferentes, nunca dividem um servidor.
- **Uma thread por conexão.** Cada evento é respondido no ambiente e no diretório que o cliente mandou, então duas sessões podem usar o mesmo servidor ao mesmo tempo.
- **Quando ele termina.**
  - Depois de 30 minutos sem conexão.
  - Quando muda um arquivo de código do próprio plugin (`hook.py` ou `quality_gates/*.py`). Ele sai sem responder e o cliente cai no fallback, então uma atualização do plugin nunca é atendida por código velho.
  - Quando uma conexão fica 10 segundos sem mandar o pedido.
- **Ao sair**, ele apaga o socket.

## Os eventos

| Evento do Claude Code | Matcher | Comando | Timeout |
|---|---|---|---|
| `SessionStart` | todos | `session-start` | 30 s |
| `UserPromptSubmit` | todos | `user-prompt` | 30 s |
| `PreToolUse` | `Write\|Edit\|MultiEdit` | `pre-edit` | 30 s |
| `PreToolUse` | `Bash` | `pre-bash` | 30 s |
| `PreToolUse` | `Agent\|Task` | `pre-agent` | 30 s |
| `PostToolUse` | `Write`, `Edit`, `MultiEdit` | `post-edit` | 60 s |
| `PostToolUse` e `PostToolUseFailure` | `Bash` | `post-bash` | 120 s |
| `SubagentStart` | todos | `subagent-start` | 30 s |
| `SubagentStop` e `Stop` | todos | `stop` | 180 s |

`pre-*` pode negar a ferramenta, `post-*` pode bloquear com o motivo e `stop` pode impedir o fim do turno. Os outros eventos só registram estado ou injetam contexto.

## A pasta de dados

O Claude Code dá ao plugin a pasta `CLAUDE_PLUGIN_DATA`, com o nome `<plugin>-<marketplace>`. O bootstrap carrega o plugin como `quality-gates@skills-dir`, então a pasta é `~/.claude/plugins/data/quality-gates-skills-dir/`.

| Caminho | Conteúdo |
|---|---|
| `sessions/` | O estado de cada sessão: arquivos editados, textos originais, testes rodados, revisões. |
| `traces/` | Por repositório, as violações deixadas passar ou pendentes, que o PR precisa mostrar. |
| `reports/` | Os relatórios do pytest que os gates leem. |
| `runtime/<chave>/` | `qg.sock`, `qg-server.lock`, `qg-client` e `qg-client.sha` de uma raiz do plugin. |
| `errors.log` | O traceback de cada falha do próprio plugin. |
| `blocks.jsonl`, `released.jsonl` | O histórico de bloqueios e de liberações. |

Arquivos de `sessions/`, `traces/` e `reports/` com mais de 14 dias são apagados.

## Quando algo falha

- **O plugin quebra num evento.** O traceback vai para o `errors.log`. Em `pre-edit`, `pre-bash` e `pre-agent` a ferramenta fica esperando a sua aprovação. Nos outros eventos, o evento passa sem checagem e aparece uma mensagem de sistema avisando.
- **Não há `cc`.** O cliente não é compilado e todo evento roda pelo `uv run`. Funciona, só fica mais lento.
- **Não há `uv`.** O fallback não roda e o Claude Code mostra o erro do hook. O `uv` é pré-requisito do plugin.

## Variáveis de ambiente

As três variáveis do quality-gates começam ligadas. Para desligar uma, defina a variável como `off` no `env` do settings ou no shell que abre o Claude Code.

| Variável | Com `off` |
|---|---|
| `QUALITY_GATES_ORCHESTRATION` | O chat principal edita Python sem o limite de 20 linhas por arquivo e por turno. |
| `QUALITY_GATES_REVIEW` | A parada do turno não exige a revisão de design. |
| `QUALITY_GATES_SERVER` | O `hook.py` não sobe o servidor, e cada evento roda `uv run hook.py`. |

## Os hooks do harmless

- **`SessionStart`:** `cat "${CLAUDE_PLUGIN_ROOT}"/rules/*.md`. O Claude Code injeta o stdout de um hook de `SessionStart` como contexto, então as regras chegam ao modelo no começo de toda sessão, inclusive depois de um compact.
- **`PreToolUse` de `Agent`:** `explore-model-effort.py` nega uma chamada de Explore sem `model` e `effort` explícitos, ou com Opus.
- **`PreToolUse` de `Bash`:** `spoiler-before-pr.py` nega `gh pr create` e `gh pr edit` enquanto o transcript da sessão, ou do subagente, não tiver uma chamada da skill `harmless:spoiler`. Sem transcript legível, o comando passa.
- **`PreToolUse` de toda ferramenta:** `subagent-context-budget.py` soma o contexto do subagente a partir do transcript dele, lido do fim para o começo (o uso da última resposta mais os resultados de ferramenta depois dela, a 4 caracteres por token). Uma linha que o Claude Code ainda está escrevendo é pulada. A partir de quatro quintos do orçamento, o hook avisa o subagente para terminar o arquivo atual e devolver a fatia. Quando a soma chega ao orçamento, a ferramenta é negada: 95k tokens no Haiku, 250k nos outros modelos. Chamadas do chat principal, que não têm `agent_id`, saem antes de ler o JSON.

## Como investigar

- Veja se o servidor está de pé: `pgrep -af quality_gates.server`.
- Veja a pasta de runtime: `ls -la ~/.claude/plugins/data/quality-gates-skills-dir/runtime/*/`.
- Leia o último erro: `tail -40 ~/.claude/plugins/data/quality-gates-skills-dir/errors.log`.
- Rode um evento à mão:
  ```sh
  echo '{}' | CLAUDE_PLUGIN_ROOT=plugins/quality-gates sh plugins/quality-gates/bin/hook user-prompt
  ```
- Para isolar o servidor, exporte `QUALITY_GATES_SERVER=off` e mate o que estiver rodando: `pkill -f quality_gates.server`.
