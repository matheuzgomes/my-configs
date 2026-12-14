# Brazilian Portuguese writing: research notes

Scope: evidence for a pt-BR writing and "humanizer" skill. Labels: NORM (a manual prescribes it), USAGE (descriptive evidence of what speakers do), AI-TELL (evidence it appears more in machine text).

Source conventions. "txt/X" is an extracted text in the research scratchpad (`/tmp/claude-1000/s/676970050617/scratchpad/txt/X`); "gh/X" is a saved GitHub file in `.../scratchpad/gh/X`. Line numbers refer to those extracted files, since page numbers are not preserved by the extraction except where an "=====PAGE n=====" marker exists. Quotes marked "(verified in text)" were grepped against the extracted file while writing this note. Items marked "(from the earlier research summary)" were read in the earlier research pass and not re-opened here; treat them as lower confidence until re-checked. No quote below comes from a summarizing fetch unless marked "as returned by the fetch tool".

## 1. Style manuals

### 1.1 Presidência da República, Manual de Redação (txt/pres.txt)
- NORM: write short, well-structured sentences in direct order. Quote (verified in text, txt/pres.txt line 613): "usar frases curtas, bem estruturadas; apresentar as orações na ordem direta e evitar intercalações excessivas. Em certas ocasiões, para evitar ambiguidade, sugere-se a adoção da ordem inversa da oração". The manual itself allows inversion to avoid ambiguity.
- NORM: foreign words are italicised and limited (line 1246: "palavras estrangeiras: palavras estrangeiras devem ser grafadas em itálico"; line 2266: Latin and foreign expressions "não incorporadas" to the language are marked). Pages 17-21, 57 and 83 of the manual cover these points, including the travessão having its own rule (from the earlier research summary; page numbers not re-checked).
- Use: official register is the baseline the other sources diverge from; it is not evidence about everyday Brazilian usage.

### 1.2 O Estado de S. Paulo, Manual de Redação e Estilo (txt/estadao.txt)
- NORM: ban of lugares-comuns. The general instructions list stock phrases to avoid, including "pano de fundo" (verified, line 264: "instigante, pano de fundo, estourar como uma bomba, encerrar com chave de ouro, segredo guardado a sete chaves, dar o último adeus. Acrescente as que puder a esta lista."). The alphabetical entry repeats it (line 6458: "\"Pano de fundo\". Lugar-comum. Não use.").
- NORM: simple words, little passive, caution with anglicisms ("checar", "performance", "justo", "implementar") and "a nível de" (general instructions 1, 2, 4, 5, 9, 12-15; from the earlier research summary).
- NORM: headline capitalisation: capital only on the first word and proper names (from the earlier research summary; not re-grepped).

### 1.3 Folha de S.Paulo, Manual da Redação (txt/folha.txt)
- NORM: "a nível de" (verified, line 8909): "a nível de – É erro; não use nunca." The entry continues that "em nível de" is acceptable where "nível" is meant, for example "em nível estadual".
- NORM: "cacoete de linguagem" (verified, line 3760): "Evite expressões pobres de valor informativo e, portanto, dispensáveis em textos noticiosos: antes de mais nada, ao mesmo tempo, pelo contrário, por outro lado, por sua vez, via de regra, com direito a, até porque." The entry adds that such phrases may give colour or irony and can be kept deliberately.
- NORM: "gerúndio" (line 5184): "Evite começar frase com essa" form. The entry begins at txt/folha.txt line 5184; read the full entry before quoting more.
- Reading: the Folha list is a newsroom prescription about information value, not a claim about machine text.

### 1.4 Microsoft pt-BR style guide (txt/msft.txt)
- NORM, possessives (verified, lines 1325-1331): "The frequent use of possessives is a feature of English language. However, in Portuguese (Brazil), possessive adjectives are not used as frequently." Example pair: en-US "Arrange your desktop icons." / pt-BR "Organize os ícones da área de trabalho."
- NORM, gerund of future (verified, lines 1731-1733): the literal translation "Estaremos chegando amanhã." "is grammatically incorrect"; the guide gives "Chegaremos amanhã" (the corrected form is from the earlier research summary).
- NORM, addressing the user (line 1536): do not translate "you" by "usuário" or by turning the sentence passive; use "você" (guide text around lines 1061 and 1536; third-person "usuário" appears only as a plural-noun workaround at line 1061).
- NORM, capitalisation (lines 1400-1401, 1989): sentence case in error messages and message capitalisation "should be sentence case in all cases".
- NORM: no comma before "e/ou/nem" in series (from the earlier research summary).
- Caveat: a localisation guide for software UI; its scope is product text.

### 1.5 Agência Senado and IPEA (from the earlier research summary)
- NORM: numbers zero to ten in words; dot as thousands separator and comma as decimal separator; "1º de fevereiro" for the first of the month; comma before "e" only with different subjects; sentence case for chapter and section titles. Manuals disagree on how to treat titles of works.

## 2. Plain language

### 2.1 Lei 15.263 of 14/11/2025 (Política Nacional de Linguagem Simples)
All of this is from the earlier research summary, source Planalto, DOU 17/11/2025; art. 7 was vetoed.
- NORM: art. 5 lists 18 techniques, including: "redigir frases em ordem direta", "redigir frases curtas", "redigir frases preferencialmente na voz ativa", "evitar o uso de substantivos no lugar de verbos", "evitar redundâncias e palavras desnecessárias", "evitar palavras estrangeiras que não sejam de uso corrente".
- Precedents: São Paulo Decreto 59.067/2019 and Lei municipal 17.316/2020.
- This is the strongest NORM source for a pt-BR skill: it is law, current, and written for Brazilian public text.

### 2.2 ENAP revision guide (txt/enapguia.txt)
- NORM (verified, lines 155-160): "A. Evite escrever frases com mais de 20 palavras. B. Dê preferência ao uso de frases em ordem direta. C. Quando possível, substitua substantivos que atuam como verbo por verbos que expressam ações diretas."
- NORM (verified, lines 163-175): avoid acronyms, jargon, unknown technical terms, and "palavras estrangeiras"; avoid "palavras 'difíceis' para seu público".
- A diagnosis exercise in the guide (page 9 marker) colours sentences over 20 words, sentences not in direct order, and nouns acting as verbs.

### 2.3 TJRS guide (txt/tjrs.txt)
- NORM (verified, line 1144-1147): "A ré apresentou contestação." is presented as harder than a version with the verb "contestar" ("A ré contestou"), because "temos o verbo contestar diretamente na frase". This is the noun-for-verb (nominalização) rule with a Brazilian court example.

### 2.4 Other plain-language material saved
txt/tjdft.txt, txt/tcees.txt, txt/spead.txt (São Paulo municipal Linguagem Simples experience reports) and txt/enapapostila.txt were extracted but not used for quotes here.

## 3. Descriptive linguistics

### 3.1 Gerundismo
- USAGE: the construction ("Eu vou estar enviando", "Ele vai estar dormindo") is widely criticised. Schmitz (txt/confl.txt, first page) reports that opinion makers label it "terrível praga", "vício", "maldito gerúndio", "modismo" (verified, lines 13-16). His article is titled "Sobre o gerúndio e 'gerundismo': uma análise de um assunto emotivo e polêmico" and argues the issue is emotive and not simply an error.
- USAGE: Torres and Coan (txt/gelne.txt) treat the same topic; the grep for "gerundismo" found no hit there, so cite it only after re-reading (from the earlier research summary).
- USAGE: Ciberdúvidas 2011 holds that it is a gerundismo only when the action is punctual (from the earlier research summary; European-leaning site).
- NORM: Microsoft rejects "Estaremos chegando amanhã" (section 1.4); Folha says not to open sentences with a gerund.
- AI-TELL: only as a cascade of trailing participial phrases ("permitindo que ..."); see 6.2 (samuelevi87 ratio 4.0). The call-centre gerundismo itself is a spoken-register fault, not shown to be machine-typical.

### 3.2 Calques and anglicisms
- USAGE, doubtful: "endereçar" (Ciberdúvidas 2010: correct but unusual); "aplicar" for "candidatar-se" (Ciberdúvidas 2022: doubtful). Both from the earlier research summary.
- No primary source found that condemns "fazer sentido", "no final do dia", "baseado em" or "performar". Do not list them as errors. VOLP was not checked for "performar".
- NORM: Estadão flags "checar", "performance", "implementar" (section 1.2).
- AI-TELL: samuelevi87 measured calques at ratio 1.0, which means no signal (section 6.2).

### 3.3 Possessives
- NORM and USAGE: Brazilian Portuguese uses possessive adjectives less often than English (Microsoft, section 1.4). A pt-BR text translated from English tends to over-use "seu/sua". Not measured on LLM text.

### 3.4 Passive voice
- USAGE: Hawad 2004 (DELTA): of 132 analytic passives in Jornal do Brasil only 32 (24%) carry an agent (from the earlier research summary; source page did not open). So the agentless passive is ordinary journalistic Portuguese.
- AI-TELL, negative: the passive is not a tell. samuelevi87 corpus: ratio 0.8 (verified, gh/samuelevi87__humanizador-ptbr__resultados_analise-v1.md "Descartados": "B11 passiva analítica (0,8)"). Ribeiro and Righetto (section 5.2) found more passive in human ENEM essays.
- NORM: plain language prefers active voice (Lei 15.263 art. 5).

### 3.5 Register and person
- USAGE: "nós" versus "a gente" counts of 562 versus 410 come only from a search snippet; treat as unverified.
- No primary source was found for "pra" and "tá", or for informal chat greetings. Do not assert norms for them from this research.

## 4. Conventions that differ from English
- NORM (Senado, section 1.5): zero to ten in words, dot thousands, comma decimals, "1º de fevereiro".
- NORM (Senado): comma before "e" only when subjects differ; Microsoft: no comma before "e/ou/nem" in a series. English serial comma habits should not carry over.
- NORM (IPEA, Senado, Estadão, Microsoft): sentence case for headings, titles and error messages. English title case is a transfer error.
- NORM (Presidência): travessão has its own rule; do not substitute it for commas by habit (see 5.1 for the machine-text evidence).
- NORM: possessives less frequent (section 1.3 and 3.3).
- NORM: second person "você" in UI text, not "usuário" or a passive (section 1.4).
- Disagreement: manuals do not agree on how to treat titles of works, so a skill should not enforce one.

## 5. Studies of LLM-generated Portuguese

### 5.1 Resende and Castilho, ACL StyGenAI 2026 (txt/style.txt)
- AI-TELL, strong for one model: em dashes per 1,000 tokens (verified, lines 398-408): human originals score "3.2 (EN), 0.0 (PT-Br), and 0.0 (ES)"; GPT originals "12.5 (EN), 9.5 (PT-Br), and 2.9 (ES)"; GPT translations "10.1 (EN), 27.3 (PT), and 25.3 (ES)". The authors call this "a near-categorical stylistic distinction between human and GPT-4o output" within the corpus.
- AI-TELL: rarer vocabulary: mean Zipf frequency PT-Br 3.51 for GPT versus 3.70 for humans (line 353 gives 3.51; the 3.70 value is from the earlier research summary). Sentences shorter than the human ones (same source summary).
- Limits: one story per condition, GPT-4o only, so generalisation to other models and genres is unproven. The authors acknowledge em-dash frequency varies (line 409).

### 5.2 Ribeiro and Righetto, E&S 2026, ENEM essays (from the earlier research summary)
- 1,800 essays (600 human, 600 GPT-4o mini, 600 QuillBot). Human perplexity higher (42.48 versus 14.78); type-token ratio higher (0.59 versus 0.52); more passive in human texts.
- AI-TELL: lower lexical diversity and lower perplexity; a student-essay genre, not general prose.

### 5.3 Paes et al., ENIAC 2025, UFOP (txt/ufop.txt, not read)
- BERT and LSTM classifiers reach 98.18% in binary human/AI detection (from the earlier research summary). The user allowed opening txt/ufop.txt locally, but it was not needed. Classifiers do not name human-readable tells.

### 5.4 IberAuTexTification, IberLEF 2024 (txt/iberoverview.txt)
- Shared task with 32,450 Portuguese instances over 7 domains (from the earlier research summary; the number was not found by grep in the overview text, so re-check before quoting). It supports detection only and does not list stylistic tells.

### 5.5 European Portuguese studies
- Rodrigues et al. (iScience 2026) and Pacheco et al. (RAPL 2025, txt/rapl.txt): LLM text is more formal and uniform, with more connectors and repetition. Verified in txt/rapl.txt: lines 37 and 67 say ChatGPT texts "apresentam uma frequência elevada de repetições e/ou tautologias"; line 64 contrasts a reduced number of connectors in some texts with recurrent use in others; line 608 mentions "muito reduzido de conectores" for another condition, so the direction on connectors is mixed in the paper and needs a re-read.
- Variety caveat: these are European Portuguese, not pt-BR.

## 6. Existing PT-BR humanizer skills (self-declared, GitHub)

### 6.1 General caution
These repositories describe their own heuristics. Only samuelevi87 reports a corpus ratio against human text. The Portuguese Wikipedia page "Sinais de texto gerado por IA", mirrored by vinicq, says the Portuguese variety is not itself an AI sign and that translated English word lists are not validated (from the earlier research summary).

### 6.2 samuelevi87/humanizador-ptbr (gh/samuelevi87__humanizador-ptbr__resultados_analise-v1.md)
Corpus (verified, line 3): "180 textos de IA (6 modelos × 30 pedidos, 67 mil palavras) contra 19 artigos da Wikipédia lusófona anteriores a 30/11/2022 (82 mil palavras)". Ratio is occurrences per thousand words in AI divided by human.
- Strong: E26 placeholder de texto-modelo 85,5; C16 linguagem de vendas 18,9; C12 vocabulário típico de IA 10,4; G11 finalidade genérica 9,8 ("para garantir", "essencial para", "a importância de"); G6 substantivos de palestra 7,9 ("jornada", "ecossistema", "pilares"); A1 "não X, é Y" 5,9; G5 verbos corporativos inflados 5,1 ("alavancar", "potencializar", "impulsionar"); E22 resíduo de chatbot (only in AI, "Se quiser, posso ajustar o tom"); C13 importância inflada (only in AI, 0,31 per thousand).
- Medium: C15 gerúndio em cascata 4,0; C14 conexão vaga 2,8; B8 travessão 2,5 (Mistral 4,7 per thousand, Claude 2,5, GPT 2,1, Llama and Nova zero); G1 conectores de redação 2,4; B6 tríade 2,2.
- Discarded (ratio at or below 1,3): B11 passiva analítica 0,8; G4 calques 1,0; G7 "realizar/efetuar" 1,3; G8 "possui" 0,6; G9 fórmulas formais 0,6; C18 "atua como/conta com" 0,4.
- Refuted hypothesis (line 37): G2 "vale ressaltar / é importante destacar" "teve zero ocorrência nos 180 textos".
- Limits: the human side is encyclopedic Wikipedia; style differs from chat or business prose, so ratios overstate generic tells. Regex phrases were narrow, so several categories are "inconclusivos".

### 6.3 eurafaeldecarvalho/humanizer-pt-br (gh/eurafaeldecarvalho__humanizer-pt-br__eval_RESULTS.md)
- 45 patterns. Eval (verified, lines 12-15): 30 AI texts before the skill average 5,93 marks; after the skill 0,00; 30 public-domain human controls 0,03. The eval measures only the repository's own heuristics, so it shows the skill removes what it looks for, not that the patterns separate AI from human in general.

### 6.4 vinicq/humanizer (gh/vinicq__humanizer__references_pt-br_padroes.md, README, references_sources.md)
- Patterns PT01 to PT86, mirroring the Portuguese Wikipedia page named above. It has a CHANGELOG and a wikipedia_revisions.json for traceability.

### 6.5 markusrdc/humanizer-pt-br (gh/markusrdc__humanizer-pt-br__pesquisa_RELATORIO.md, testes_AVALIACAO.md)
- Has a research report and an evaluation with blind judging by Claude instances. The judges are models, so the evaluation is not human ground truth.

### 6.6 PedroLLou/humanizador (gh/PedroLLou__humanizador__README.md)
- 42 patterns; claims without data.

### 6.7 Others saved
gh/Esl1h__humanize-br__README.md and eval.md, gh/NAbobo101__humanizer-ptbr__README.md were saved and not summarised here. blader/humanizer issue #361 asks for a pt-BR reference; that is a demand signal, not evidence.

## 7. Gaps
- researchgate, leismunicipais and scielo (DELTA, Linguagem em Discurso) sources did not open, so Hawad 2004 is second-hand.
- "nós" versus "a gente" numbers (562 versus 410) are from a search snippet only.
- No primary source for "pra", "tá", or informal chat greetings.
- Ciberdúvidas leans toward European Portuguese.
- VOLP not checked for "performar".
- All LLM-text studies are for one or two model families, mostly GPT-4o and GPT-4o mini; none covers current Claude models. The samuelevi87 corpus covers six models but is Wikipedia-contrasted.
- Torres and Coan (txt/gelne.txt) and the IberAuTexTification instance count did not match a grep and need a manual re-read.
- Page numbers for the manuals are partly missing; line numbers refer to extracted text.

## Candidate tells

| Candidate tell | Example | Label | Sources |
|---|---|---|---|
| Em dash used as a general connector | "O resultado — surpreendente — veio rápido" | AI-TELL (GPT-4o, one study); NORM (Presidência has a rule for travessão) | 5.1 txt/style.txt 398-408; 6.2 B8 |
| "Não X, é Y" contrast | "Não é apenas uma ferramenta, é um ecossistema" | AI-TELL (ratio 5,9) | 6.2 A1 |
| Stock AI vocabulary and talk nouns | "jornada", "ecossistema", "pilares" | AI-TELL (ratios 10,4 and 7,9) | 6.2 C12, G6 |
| Inflated corporate verbs | "alavancar", "potencializar", "impulsionar" | AI-TELL (5,1) | 6.2 G5 |
| Generic purpose phrases | "para garantir", "essencial para", "a importância de" | AI-TELL (9,8) | 6.2 G11 |
| Sales language | promotional adjectives | AI-TELL (18,9) | 6.2 C16 |
| Template placeholders and chatbot residue | "[Nome da Empresa]", "Se quiser, posso ajustar o tom" | AI-TELL (85,5; only in AI) | 6.2 E26, E22 |
| Cascade of trailing gerunds | "..., permitindo que ..." | AI-TELL (4,0) | 6.2 C15 |
| Gerundismo of the call centre | "Vou estar enviando" | NORM (Microsoft) and USAGE (disputed) | 1.4, 3.1 |
| Vague connection and heavy connectors | "Nesse contexto", "Além disso" in every paragraph | AI-TELL (2,8; 2,4; mixed in European study) | 6.2 C14, G1; 5.5 txt/rapl.txt |
| Forced triad | three nouns ending a sentence | AI-TELL (2,2) | 6.2 B6 |
| Newsroom stock phrases | "antes de mais nada", "por outro lado", "por sua vez", "via de regra" | NORM (Folha) | 1.3 txt/folha.txt 3760 |
| "a nível de" | "a nível de empresa" | NORM (Folha: error; Estadão avoids) | 1.2, 1.3 |
| Lugar-comum | "pano de fundo" | NORM (Estadão) | 1.2 txt/estadao.txt 264, 6458 |
| Noun in place of verb | "apresentou contestação" instead of "contestou" | NORM (Lei 15.263, ENAP, TJRS) | 2.1 to 2.3 |
| Sentence over 20 words, inverted order | long subordinate chains | NORM (ENAP, Lei 15.263, Presidência) | 2.2, 1.1 |
| Unneeded foreign words | anglicisms with a common Portuguese word | NORM (Lei 15.263, ENAP, Presidência, Estadão) | 2.1, 2.2, 1.1, 1.2 |
| Excess possessives | "Organize seus ícones da sua área de trabalho" | NORM (Microsoft) | 1.4 |
| Title case in headings | "Como Fazer Um Bom Texto" | NORM (IPEA, Senado, Estadão, Microsoft) | 1.2, 1.4, 1.5 |
| Number and date format from English | "1,000", "February 1st" style | NORM (Senado) | 1.5 |
| "usuário" or passive for "you" in UI | "O usuário deve ..." | NORM (Microsoft) | 1.4 |
| Analytic passive | "foi realizado" | USAGE (ordinary; ratio 0,8): not a tell | 3.4, 6.2 |
| Calques such as "fazer sentido" | "isso faz sentido" | no source condemns; ratio 1,0: not a tell | 3.2, 6.2 G4 |
| "vale ressaltar" | "Vale ressaltar que" | not found in current models (zero in 180 texts); weak | 6.2 G2 |
| Lower lexical diversity | repeated vocabulary, short sentences | AI-TELL (genre-limited, GPT-4o) | 5.1, 5.2 |
