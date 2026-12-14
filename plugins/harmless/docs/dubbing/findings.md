# Natural Brazilian Portuguese: corpus and experiments

Evidence behind `skills/dubbing`. The literature review is in [research.md](research.md). Data and scripts of the run of 2026-12-09 stayed out of the repository: the corpora hold colleagues' text and session transcripts.

## Corpora

| Corpus | Source | Texts | Words |
|---|---|---|---|
| H, human | Pull request bodies, review and issue comments by people in the organization's repositories, written before 2025-01-01, bots removed | 1153 | 30643 |
| HU, human chat | The user's own prompts in the Claude Code transcripts | 836 | 25241 |
| prM, rvM, 2026 | Pull request bodies (prM) and comments (rvM) posted from people's accounts in 2026, much of it agent-written | 2994 + 2279 | 600361 + 176648 |
| AIT, agent chat | Portuguese replies of the assistant in the Claude Code transcripts, paragraphs in Portuguese only | 4479 | 552503 |
| AIB, review bots | Portuguese comments of review bots (CodeRabbit, Cursor, Claude, Codex) | 122 | 21456 |

Code blocks, inline code, URLs, paths and markup tags were removed before counting. A text counts as Portuguese when it has at least three Portuguese function words and twice as many as English ones.

Comparing word n-grams with weighted log-odds (Monroe et al., "Fightin' Words") ranked topic words first (teste, hook, gate), so the comparison below counts a list of candidate marks, taken from the research and from reading the n-gram list, per 10,000 words.

## Marks that separate agent text from human text

| Mark, per 10k words | H | prM | rvM | AIT | AIB |
|---|---|---|---|---|---|
| em dash (—) | 0 | 48.85 | 37.59 | 1.9 | 15.38 |
| bold label opening a line | 0 | 25.7 | 20.72 | 85.45 | 9.79 |
| English heading | 0.33 | 43.17 | 0 | 0 | 5.59 |
| Title Case heading | 0 | 2.45 | 0.17 | 0.05 | 0 |
| curly quotes | 0 | 9.33 | 3.17 | 0 | 13.05 |
| emoji | 4.57 | 17.94 | 24.17 | 5.61 | 173.84 |
| "passa a" + infinitive | 0.33 | 19.4 | 6.85 | 7.93 | 3.26 |
| "os dois", "ambos", "os três" | 1.96 | 9.71 | 12.34 | 24.52 | 1.4 |
| closing offer ("Quer que eu", "Se quiser, posso") | 0 | 0 | 0 | 3.24 | 0 |
| trailing gerund clause | 2.94 | 3.23 | 1.19 | 0.33 | 5.13 |
| inflated words | 3.26 | 4.31 | 5.49 | 2.03 | 6.99 |
| mean sentence length (words) | 15.3 | 17.1 | 15.9 | 14.8 | 33 |

Each of these became a rule. The em dash went from 0 in human text to 49 per 10k words in 2026 pull requests; the bold label from 0 to 85 in agent chat; English headings ("Summary", "Test plan") from 1 to 43 in pull requests.

## Candidates that do not separate them

| Candidate, per 10k words | H | prM | rvM | AIT | AIB |
|---|---|---|---|---|---|
| formal connectives ("além disso", "no entanto"...) | 14.36 | 0.83 | 3.23 | 0.71 | 9.32 |
| "fazer sentido" | 22.52 | 0.08 | 5.66 | 1.23 | 0 |
| passive with "ser" | 22.84 | 21.44 | 19.08 | 16.71 | 12.12 |
| "realizar/efetuar" + noun | 1.63 | 0.12 | 0.28 | 0.09 | 0 |
| gerundismo ("vou estar enviando") | 0.33 | 0 | 0 | 0.02 | 0 |
| "endereçar" | 0 | 0.05 | 0.06 | 0.05 | 0 |
| "é importante ressaltar" | 0.33 | 0 | 0 | 0.05 | 0 |
| "vale destacar" | 0 | 0.05 | 0.23 | 0.11 | 0 |
| possessive seu/sua | 13.38 | 5.95 | 3.11 | 20.38 | 1.86 |

None of these became a rule. People here use formal connectives and "fazer sentido" more than the agents do, and the classic tells of the Portuguese style guides (gerundismo, "endereçar", "é importante ressaltar") barely occur on either side. The skill says so, to keep an agent from "fixing" them.

## Register (a choice, not a rule)

| Marker, per 10k words | H | prM | rvM | AIT | AIB |
|---|---|---|---|---|---|
| "pra" | 56.13 | 6.78 | 23.78 | 4.94 | 1.4 |
| "para" | 202.98 | 97.94 | 118.54 | 103.87 | 93.68 |
| "a gente" | 5.87 | 0.07 | 2.66 | 0.58 | 0 |
| tá, né, vc, pq, blz... | 30.02 | 6.25 | 9.57 | 1.32 | 1.4 |
| "não há" | 1.31 | 6.36 | 10.42 | 3.51 | 2.8 |

People here write "pra" 11 times as often as the agents and use "a gente", "tá" and "né"; agent text is more formal. Whether the skill should move the register is left to the team.

## Experiment

Tasks: 24 writing tasks in four genres (review comments from notes, pull request title and body from notes, Slack message from notes, rewrite of an agent-sounding text), 16 for development and 8 held out. Each output was scored by a regex detector of the marks above, by a local LanguageTool 6.6 (pt-BR, typography and style categories off) and by a Sonnet judge that checked each fact of the task and listed invented claims, seeing the variants of one task together, shuffled and unlabelled. Generation ran through `claude -p` with no tools, the variant added with `--append-system-prompt-file`, in the user's normal environment (its CLAUDE.md and hooks included, which already keep em dashes out).

Variants: V0 none; V1 twelve rules in English; V2 the same rules as before/after pairs; V3 the five strongest rules; V4 the existing English `natural-writing` skill; V5 V1 in Portuguese; V6 V1 after fixing what the development run lost (keep numbers the source gives, keep a real offer in a rewrite); V7 V6 as a section appended to `natural-writing`.

| Run | Texts | Words per text | Marks per 100 words | Texts with no mark | Facts lost | Invented claims |
|---|---|---|---|---|---|---|
| dev, Sonnet, V0 | 16 | 86 | 2.53 | 2/16 | 0 | 10 |
| dev, Sonnet, V1 | 16 | 63 | 0.1 | 15/16 | 2 | 4 |
| dev, Sonnet, V2 | 16 | 58 | 0.43 | 13/16 | 1 | 5 |
| dev, Sonnet, V3 | 16 | 62 | 1.01 | 9/16 | 1 | 5 |
| dev, Sonnet, V4 | 16 | 77 | 1.95 | 7/16 | 0 | 8 |
| dev, Sonnet, V5 | 16 | 67 | 0 | 16/16 | 3 | 4 |
| dev, Sonnet, V6 | 16 | 68 | 0.37 | 13/16 | 2 | 2 |
| dev, Sonnet, V7 | 16 | 56 | 1.01 | 11/16 | 1 | 0 |
| held out, Sonnet, V0 | 16 | 77 | 2.04 | 5/16 | 0 | 4 |
| held out, Sonnet, V6 | 16 | 61 | 0.31 | 14/16 | 0 | 0 |
| held out, Opus, V0 | 8 | 99 | 2.4 | 1/8 | 0 | 19 |
| held out, Opus, V6 | 8 | 58 | 0.43 | 6/8 | 0 | 9 |

LanguageTool found no grammar error the rules added: its hits are spelling flags on jargon ("nit", "INFO", "import") in every variant.

What the runs settled:
- A short list of rules beats a long general skill: V4 (`natural-writing`, 1,153 words) left 1.95 marks per 100 words, and the same rules appended to it (V7) left 1.01, against 0.10 to 0.37 for the rules alone. So the rules stand as their own skill.
- Rules beat before/after pairs (0.10 against 0.43), and all twelve beat the five strongest (0.10 against 1.01).
- English and Portuguese instructions do equally well (0.10 and 0.00 marks; 2 and 3 facts lost of about 90). The skill is in English like the rest of the plugin.
- The first version dropped real offers and a count the source gave; V6 fixed both and lost no fact on the held-out tasks.

Behaviour evals (`evals/dubbing-*`, two runs per arm, 2026-12-09, after splitting the judge into facts and marks): the skill loaded in every run of the four cases. Review, rewrite and team message passed every grader with the skill; the team message failed the marks without it. The pull request case failed with and without the skill: `spoiler` loads with it and its template brings English words ("Blast radius", "service, reversible") and bold labels, because `spoiler` writes pull requests in English. Which language pull requests use is a decision for the team, not something the rules can settle.

Spend: about US$ 22 for generation and judging.

## Rules from the literature

On 2026-12-09 the skill was widened from the team's genres (review comments, pull requests, Slack) to any Portuguese text a person reads. The corpus above covers only those genres, so the rules added for the wider scope rest on [research.md](research.md):

| Rule | Evidence |
|---|---|
| 6, Brazilian number and date format | NORM: Agência Senado, IPEA (research 1.5, 4) |
| 8, "não é X, é Y" | AI-TELL: ratio 5.9 in samuelevi87 (research 6.2, A1) |
| 11, forced triad | AI-TELL: ratio 2.2 (research 6.2, B6) |
| 12, sales words and purpose filler | AI-TELL: ratios 18.9, 10.4, 9.8, 7.9 and 5.1 (research 6.2, C16, C12, G11, G6, G5) |
| 13, needless possessives | NORM: Microsoft pt-BR guide (research 1.4, 3.3); agent chat 20.4 per 10k words against 13.4 in human text, above |
| 14, "a nível de" | NORM: Folha, Estadão (research 1.2, 1.3) |
| 16, residue of the request | AI-TELL: only in AI text (research 6.2, E22, E26) |
| 17, register | the "pra" and "a gente" counts above; the skill keeps the register it finds and does not move it |

The literature ratios compare agent text with Wikipedia, so they overstate how often these marks separate agent text from human chat or business prose.

## Limits

- Human text before 2025 is short (25 words per pull request body), so marks of long text, such as headings, rest on few human texts.
- The 2026 corpora mix human and agent text, which is why they show the marks; they are not a clean agent sample.
- Agent chat (AIT) comes from one person's sessions, under writing rules that already remove many marks.
- The judge is a model; no person rated the texts.
