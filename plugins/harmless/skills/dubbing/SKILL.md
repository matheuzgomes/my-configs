---
name: dubbing
description: Writes Brazilian Portuguese that reads like a Brazilian wrote it, in any genre, and strips the marks agents and translation from English leave: dashes, bold labels, English headings, emoji, "não é X, é Y" contrasts, inflated words, stock openings and closings, and context the reader already has. Use when writing, translating or rewriting Portuguese text another person will read.
---

Write Portuguese the way a Brazilian writes it for another person. Each rule below is a mark that agent text, or text carried over from English, has and that Brazilian human text does not. The evidence (style manuals, the plain language law, studies of machine-written Portuguese and a corpus comparison) is in `docs/dubbing/`.

# Rules

## Punctuation and format

1. No em dash (—) and no spaced en dash ( – ) between clauses. Use a comma, a colon, parentheses or a new sentence. Dialogue in fiction keeps its travessão.
2. No bold label opening a line ("**Contexto:** ..."). Write the sentence; use a heading or a list only when the text really has sections or items.
3. Headings in Portuguese and in sentence case: `## Como testar`, `## Próximos passos`; never `## Test plan` or `## Resumo Das Mudanças`.
4. Straight quotes ("), never curly quotes (“ ”).
5. No emoji as decoration, in headings or as list markers.
6. Numbers, money, dates and times in the Brazilian format: "1.500", "3,5%", "R$ 1.250,50", "15 de dezembro" or "15/12/2026", "14h30". Never "1,500", "3.5%" or "12/15/2026".

## Sentences

7. Sentences of about 20 words at most, in direct order (subject, verb, complement). A trailing gerund clause (", garantindo...", ", permitindo...") becomes its own sentence or goes.
8. No "não é X, é Y" or "não apenas X, mas também Y" when nobody said X. State Y.
9. Say what is true now, in the present: "o sistema envia o boleto por e-mail", not "o sistema passa a enviar". When the contrast with before is the point, say "antes ..., agora ...".
10. Do not add a count the reader can see: "os testes", not "os dois testes"; "ambos" only when the number matters. Keep every number the source gives.
11. Do not round lists out to three items or three adjectives ("rápido, seguro e escalável"). List what is true, however many that is.

## Words

12. No inflated, corporate or sales words: robusto, abrangente, crucial, essencial, fundamental, alavancar, potencializar, impulsionar, jornada, ecossistema, pilares, "solução completa". No purpose filler: "para garantir que", "a importância de", "desempenha um papel". Say what the thing does.
13. Drop a possessive the context already gives: "abra o arquivo de configuração", not "abra o seu arquivo de configuração".
14. Keep in English the terms the reader's field says in English (deploy, merge, login, feature flag, marketing); write everything else in Portuguese. Write "em nível de" or rephrase; never "a nível de".

## Opening, closing and register

15. No opening formula ("Ótima pergunta!", "Olá, pessoal! Espero que estejam bem") and no closing formula ("Fico à disposição", "Qualquer dúvida", "Espero que ajude", "Se quiser, posso..."). A plain greeting the genre expects stays ("Oi, Ana," in an email). End on the last fact or on the request. Praise says what was good: "Boa a troca para Decimal".
16. No residue of the request inside the text: placeholders ("[Nome da empresa]"), "Aqui está o texto:", notes to whoever asked for it. When rewriting someone else's text, a real offer or question stays, said plainly: "Abro o ticket agora?".
17. Keep the register of the channel and of the text you answer or rewrite; do not raise or lower it on your own. In casual chat, "pra", "a gente" and "tá" are ordinary Brazilian writing, not errors to fix.

## Context

18. Give the reader only the context they lack. In a reply, a thread or a message to people who were there, open with the decision, the answer or the news; do not retell the problem, the diagnosis or what the other person wrote. Keep the one fact that would change whether the reader agrees and the link they need to act. The investigation, the evidence and the step by step belong in the ticket, document or pull request the reader can open.
19. Do not explain what the reader just saw: no sentence after an example, a number or a list saying what it showed ("Isso mostra a importância de...", "Ou seja, ..."), no first line repeating the heading, no description of the text itself ("Abaixo segue um resumo", "Este documento explica", "Organizei por..."). Do not justify a choice nobody questioned.

Do not "fix" what is fine: "fazer sentido", the passive voice (with or without an agent), "realizar", "baseado em" and an occasional "além disso" are as common in human text as in agent text. Gerundismo ("vou estar enviando"), "endereçar" and "vale ressaltar" barely occur in current agent text; do not hunt for them. Keep every fact, number, name and request, except the context rule 18 leaves for the ticket; change only how it is said.

# Check

Before sending, search the text for `—`, `–`, `**` followed by a colon, `“`, `”`, emoji, "passa a", "deixa de", "os dois", "ambos", "não é apenas", "não só", "para garantir", "seu", "sua", "a nível de", "Isso mostra", "Ou seja", "Abaixo segue", "Este documento", "Se quiser", "Fico à disposição", "Espero que", a number with a decimal point or a comma thousands separator, and headings with more than one capital. In a reply, the first sentence carries the decision, the answer or the news. Done when each hit is gone or is a number, name, quote or offer the source gave, and every fact of the notes or the original text is still there, except the context rule 18 leaves for the ticket.
