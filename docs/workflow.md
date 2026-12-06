# Fluxo de desenvolvimento

A ordem das skills do harmless numa tarefa depende do ponto de partida: você já sabe o que quer, ainda não sabe pedir direito, algo quebrou ou um erro do agente se repetiu. Em cada caminho, você decide em pontos fixos, e os gates do quality-gates conferem o código pelo caminho.

## Visão geral

```mermaid
flowchart TD
    start{"Ponto de partida"}
    start -->|Sei o que quero| hw["homework: design"]
    start -->|Não sei pedir direito| sh["sharpen: aprofunda o pedido"]
    start -->|Algo quebrou ou ficou lento| au["autopsy: causa e soluções"]
    start -->|Um erro do agente se repetiu| gr["grudge: vira um check"]
    sh --> hw
    au -->|Você escolhe a solução| hw
    hw -->|Saída rápida, sem design| small{"Até 20 linhas num arquivo?"}
    hw -->|Você aprova o design| le["leash: fatias e contratos"]
    small -->|Sim| main["Chat principal edita"]
    small -->|Não| le
    le --> impl["Implementadores Haiku, uma fatia cada"]
    impl --> re["receipts: confere, revisor Sonnet, triagem"]
    re -->|Gaps e achados aceitos| impl
    re --> sp["spoiler: título e corpo do PR"]
    main --> sp
    sp -->|Você manda abrir| pr["Pull request"]
    pr -.->|Erro repetido na revisão| gr
```

Cada skill tem quem a chama:
- **Só você**, digitando o comando: `/harmless:sharpen`, `/harmless:homework`, `/harmless:autopsy` e `/harmless:grudge`. Elas têm `disable-model-invocation: true`, então o agente nunca entra nelas por conta própria.
- **O agente**, sozinho, quando chega a hora: `leash` antes de chamar um implementador, `receipts` quando a última fatia responde e `spoiler` ao criar ou editar um PR. A regra de `rules/agents.md` manda chamar o `leash` e o `receipts`. O gate de 20 linhas do quality-gates aponta o `leash` quando nega uma edição grande. O hook `spoiler-before-pr.py` nega `gh pr create` e `gh pr edit` até o `spoiler` ser chamado.

Os passos em que você decide estão marcados nas setas: aprovar o design, escolher a solução da autopsy e mandar abrir o PR. Commit e push também só acontecem com uma ordem sua, uma por vez.

## Quando você já sabe o que quer

A ordem é `homework`, `leash`, implementadores, `receipts` e `spoiler`.

1. **`/harmless:homework <tarefa>`** desenha a mudança antes de qualquer código.
   - **Saída rápida.** Se cada comportamento pedido já tem fonte, seja o próprio pedido, um chamador ou o código vizinho, e nenhuma decisão está em aberto, ela responde em cinco linhas e não cria arquivo. A tarefa segue direto para a implementação.
   - **Design curto.** Para uma mudança dentro de um módulo, sem nome público novo: Ground, Interface, Behaviours e Out of scope, um terço de página.
   - **Design completo.** Para o resto: todas as seções, até 900 palavras, em `.scratch/design/<tópico>.md`.
   - **Teste do construtor.** Um Haiku novo lê só o design e lista as perguntas que precisaria fazer para construir aquilo. O design é corrigido até zerar as perguntas, em no máximo três rodadas.
   - **Página para você.** Ela gera um HTML ao lado do design, com o antes e o depois, o diagrama, as decisões e os riscos, e abre no navegador.
   - Ela para e espera a sua aprovação. Nada é construído antes disso.
2. **`harmless:leash`** corta o design aprovado em fatias. Cada fatia cabe num implementador: até três arquivos de código e 1.500 linhas lidas, dentro de 95 mil tokens. Cada uma recebe um contrato com oito seções fixas, e cada comportamento do design vira uma linha `given, when, then` de exatamente um contrato.
3. **Implementadores**, um subagente Haiku por fatia. Fatias com arquivos disjuntos começam juntas, e o chat principal espera.
4. **`harmless:receipts`**, quando a última fatia responde:
   - Roda a suíte e confere que cada comportamento tem um teste que falharia sem ele, que cada assinatura existe como no design e que nenhum arquivo fora dos contratos mudou.
   - Chama um revisor novo, Sonnet com esforço baixo. Com o quality-gates instalado, o revisor é o `design-reviewer`.
   - Faz a triagem: um achado é aceito quando traz uma sequência concreta que termina num resultado errado, no código que a mudança escreveu. Todo achado recebe veredito, aceito ou rejeitado, com o motivo.
   - Os gaps e os achados aceitos voltam ao implementador como linhas de contrato. Se ele já passou de 80 mil tokens, vão para um implementador novo.
5. **`harmless:spoiler`** escreve o título e o corpo do PR a partir do diff, do design e das medições que foram feitas de verdade: diagrama, evidência, o que revisar primeiro e o raio de impacto. A prosa fica em até 150 palavras num PR com menos de 200 linhas mudadas, e em até 300 acima disso. O PR é criado só quando você manda.

## Quando você ainda não sabe pedir direito

A ordem é `sharpen`, depois o caminho acima a partir do `homework`.

**`/harmless:sharpen <pedido>`** aprofunda o pedido sem alargá-lo:
- o que um profissional de ponta faria e o pedido não pede
- de que material bruto ele partiria
- que métodos e ferramentas usaria
- o que, além de você e do agente, mostraria que o resultado está certo

Depois ela reescreve o pedido para exigir isso tudo, incluindo um protótipo para cada escolha que um experimento consegue decidir. As escolhas de produto ou de preferência ficam para você. O pedido reescrito é o que entra no `homework`.

## Quando algo quebrou ou ficou lento

A ordem é `autopsy`, a sua escolha da solução e depois o caminho a partir do `homework`.

**`/harmless:autopsy <sintoma, trace ou alerta>`** investiga a partir da evidência bruta: logs, traces, métricas e o código no ponto da falha. Ela grava tudo em `.scratch/incident/<tópico>.md`. Em produção, só leitura: um comando que ela não pode rodar entra no arquivo para você rodar. Ela entrega causas e soluções ordenadas e para. A solução que você escolher vira a tarefa do `homework`.

## Quando um erro do agente se repetiu

**`/harmless:grudge <o erro>`**, ou sem argumento para ela procurar os repetidos, transforma o erro num check que falha sozinho da próxima vez:
- Começa do erro em si: o diff, o achado do revisor, a sua correção na conversa, os comentários do PR, os reverts e o que o trace do quality-gates deixou passar.
- Decide onde o conserto mora: no harness, se qualquer repositório cometeria aquele erro, ou neste repositório.
- Sobe a escada do mais forte para o mais fraco: estrutura, tipo, lint ou gate, teste e, só no fim, uma instrução escrita.
- O check novo precisa ser visto vermelho antes de valer.

## Mudanças pequenas

Nem toda tarefa passa pelo fluxo inteiro.
- **Até 20 linhas de código Python num só arquivo por turno, ou só testes, config e docs:** o chat principal faz direto, sem leash nem implementador.
- **Acima disso:** o gate de 20 linhas do quality-gates nega a edição e aponta o `leash`. A variável `QUALITY_GATES_ORCHESTRATION=off` desliga esse gate.
- **Saída rápida do homework:** pula o design, mas a mudança ainda respeita o limite de 20 linhas.

## O que os gates fazem pelo caminho

As skills pedem o fluxo acima. Os hooks garantem a parte que não pode depender da memória do agente. O detalhe de como eles rodam está em [runtime.md](runtime.md).

| Momento | Quem confere | O que acontece |
|---|---|---|
| Início da sessão | harmless | As regras de `rules/` entram no contexto. |
| Chamada de Explore | harmless | Negada sem `model` e `effort`, ou com Opus. |
| Cada ferramenta de um subagente | harmless | Negada quando o contexto passa de 95 mil tokens no Haiku ou 250 mil nos outros modelos. |
| Cada edição de Python | quality-gates | Lint, tipos e complexidade nas linhas mudadas. A edição bloqueia até ser corrigida. |
| Fim do turno | quality-gates | Os testes que rodaram precisam continuar verdes, e as linhas novas precisam de cobertura. |
| Fim do turno do chat principal | quality-gates | A revisão de design precisa estar feita, com triagem, em no máximo duas rodadas. |
| `gh pr create` | quality-gates | Negado enquanto o corpo não mostrar o que os gates deixaram passar. |
| `gh pr create` e `gh pr edit` | harmless | Negados enquanto a sessão não tiver chamado a skill `spoiler`. |

Na parada, um achado liberável sai de duas formas. Com a linha `caminho: regra: motivo` no fim da resposta, ele passa na parada seguinte. Sem essa linha, ele bloqueia duas paradas e passa com o motivo "released after two blocks without a justification line". Nos dois casos, o PR mostra o achado e o motivo. Um subagente responde só pelas falhas nos arquivos que ele editou, e arquivos que o git ignora não são julgados.

## Resumo das skills

| Skill | Quando entra | Sai com | Próximo passo |
|---|---|---|---|
| `sharpen` | O pedido ainda é raso | O pedido reescrito | `homework` |
| `autopsy` | Algo quebrou ou ficou lento | `.scratch/incident/<tópico>.md` com soluções ordenadas | Você escolhe e vai para `homework` |
| `homework` | Antes de qualquer código | Cinco linhas, ou `.scratch/design/<tópico>.md` mais a página HTML | Você aprova e vai para `leash` |
| `leash` | Antes de chamar um implementador | Um contrato por fatia | Implementadores |
| `receipts` | A última fatia respondeu | Os comportamentos com teste, os achados aceitos e rejeitados | Correções ou `spoiler` |
| `spoiler` | Ao criar ou editar um PR | O título e o corpo | Você manda abrir |
| `grudge` | Um erro se repetiu | Um check visto vermelho | Um PR no harness ou no repositório |
