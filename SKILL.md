---
name: asd-ste100
description: "Use quando um texto em inglês precisa ser interpretado sem um humano para resolver ambiguidades — descrições de ferramentas, mensagens de erro, instruções entre agentes, system prompts, relatórios de status — e uma interpretação errada tem custo real, ou quando o texto parece denso, cheio de ressalvas ou fácil de interpretar errado. Gatilhos (mantidos em inglês para correspondência): disambiguate, STE100 rewrite, apply Simplified Technical English, plain-language rewrite, controlled-language rewrite, rewrite so an agent cannot misread this. Não usar para textos criativos ou de marketing."
metadata:
  version: 0.4.1
---

# Simplified Technical English (ASD-STE100)

O ASD-STE100 é um padrão de linguagem controlada criado pela indústria aeroespacial e de defesa (ASD, a AeroSpace and Defense Industries Association of Europe) para impedir que técnicos de manutenção interpretem mal instruções em inglês. O padrão remove as duas maiores fontes de má interpretação: palavras com mais de um significado e frases com mais de uma estrutura possível.

Esta skill reaproveita essa mesma disciplina para outro leitor: um **agente de IA ou um sistema downstream** que precisa interpretar uma string em inglês — uma mensagem de erro, a descrição de uma ferramenta, uma instrução entre agentes, um relatório de status — sem um humano no circuito para resolver a ambiguidade. Se um técnico de manutenção pode interpretar mal "close the valve" como um adjetivo ("the valve that is near") em vez de um comando, um modelo de linguagem também pode.

## Quando usar esta skill

- A saída de um agente (explicação, instrução, mensagem de log, descrição de ferramenta) parece densa, cheia de jargão ou ambígua.
- O texto será consumido por outro agente, por um pipeline de tradução ou por um leitor não nativo de inglês, e interpretar mal tem custo real.
- Você está escrevendo um prompt, uma mensagem de sistema ou uma descrição de ferramenta e quer remover a ambiguidade antes que um modelo a veja.
- Você quer uma comparação **antes/depois** mostrando exatamente qual regra foi violada e como a reescrita a corrige. Peça-a — a saída padrão é só o texto reescrito (veja Formato de saída).

Esta skill não serve para textos criativos ou de marketing — o STE é deliberadamente plano e literal. Não a aplique a textos em que voz, nuance ou persuasão são o ponto.

## Dois modos

Escolha um modo antes de reescrever. Se o usuário não disser qual, infira-o a partir do tipo de texto. Mantenha a escolha internamente, a menos que o usuário peça a tabela de regras (veja Formato de saída).

**Strict** — procedimentos, mensagens de erro, descrições de ferramentas e funções, instruções entre agentes, textos de segurança. Use-o em qualquer lugar onde uma leitura errada tem custo. Aplique todas as regras abaixo, incluindo os limites rígidos de comprimento e a disciplina de um significado por palavra.

**STE-flavored** — READMEs, descrições de PR, changelogs, prosa explicativa. Aplique integralmente as regras estruturais e trate as regras lexicais como consultivas (veja Regras centrais de reescrita para essa divisão). Na prática, isso significa manter os limites de comprimento de frase, voz ativa, tempos simples, nenhum phrasal verb, nenhum ponto e vírgula, nenhuma nominalização e nenhum adjetivo de marketing, mas abandonar o bloqueio de um significado por palavra: a prosa precisa de alguma variedade, e uma reescrita estrita de prosa parece uma troca de personalidade em vez de um esclarecimento.

Os dois modos e a divisão estrutural/lexical são a mesma distinção vista de dois lados. A divisão diz quais regras esta skill consegue verificar sem o dicionário da ASD. Os modos dizem quais delas aplicar a um certo tipo de texto.

## Fonte e escopo

Esta skill codifica as **categorias de regras** do ASD-STE100 Issue 9 (jan. 2025): 53 regras de escrita distribuídas por 9 seções, cobrindo escolha de palavras, gramática, estrutura de frases e estilo, apoiadas por um dicionário de cerca de 900 palavras aprovadas (um significado e uma classe gramatical cada) e cerca de 1.200 palavras a evitar, com substituições sugeridas. Veja `references/writing-rules.md` para o resumo completo das regras e as citações.

Ela **não** reproduz literalmente o dicionário de cerca de 900 palavras aprovadas da ASD. O ASD-STE100 é gratuito para obter, mas não é livre para redistribuir: a Issue 9, página 2, afirma que "no reproduction or publication of it, in whole or in part, shall be made without the written authority of an officer of ASD", e concede direitos gratuitos de reprodução apenas a oito categorias listadas de organizações (associações-membro da ASD/AIA/AIAC e suas empresas-membro e clientes, ministérios de defesa dos estados-membros, A4A, autoridades de aeronavegabilidade, e universidades e institutos de pesquisa para fins educacionais). Este projeto não está em nenhuma delas, então o dicionário fica fora deste repositório.

Em vez disso, esta skill aplica o *princípio subjacente* (escolha a palavra mais simples e comum disponível e use-a sempre do mesmo jeito), em vez de verificar contra uma lista fixa de palavras. Quando a redação exata aprovada pela ASD importa (por exemplo, em documentação real de manutenção de aeronaves), obtenha o padrão e confira palavra por palavra no dicionário real. Solicite-o na [página oficial de downloads](https://www.asd-ste100.org/STE_downloads.html) — observe que se trata de um formulário que envia por e-mail um link, não de um download direto.

## Regras centrais de reescrita

As regras do STE se dividem em dois tipos, e esta skill só consegue entregar plenamente um deles. **Regras estruturais** são autocontidas: descrevem a forma da frase, e você pode aplicá-las apenas pela descrição. **Regras lexicais** são definidas inteiramente pelo dicionário oficial de cerca de 900 palavras, que esta skill deliberadamente não reproduz (veja Fonte e escopo). Sem esse dicionário, as regras lexicais se degradam de um padrão verificável para uma preferência por palavras simples.

Aplique as regras estruturais com confiança. Aplique as regras lexicais como uma direção a seguir, e diga isso em sua saída, em vez de sugerir uma conformidade com o dicionário que você não pode verificar.

### Regras estruturais — aplique estas

| Regra | Fazer | Não fazer |
|---|---|---|
| Voz ativa | "The agent deletes the file." | "The file is deleted (by the agent)." — a menos que o agente seja realmente desconhecido ou irrelevante |
| Sem phrasal verbs (regra 9.3) | "Remove the panel." / "Start the job." | "Take off the panel." / "Spin up the job." — um verbo de duas palavras tem significados que as partes não preveem |
| Uma instrução por frase | "Open the file. Read line 3." | "Open the file and read line 3, then check if it matches." |
| Comprimento de frase | ≤20 palavras para instruções/procedimentos, ≤25 palavras para descrições | Frases longas, com orações compostas ou subordinadas |
| Sem ponto e vírgula (regra 8.1) | Divida em frases separadas | Qualquer ponto e vírgula — o STE proíbe o sinal por completo, não apenas como conector de orações. (A regra 8.1 permite todas as outras marcas de pontuação padrão. O travessão *não* é proibido pelo STE, embora muitas vezes indique uma frase que deveria ser dividida.) |
| Pilhas de substantivos | ≤3 palavras empilhadas como sintagma nominal ("fuel pump valve") | Pilhas de 4 ou mais palavras ("high pressure fuel pump inlet valve assembly") |
| Sem elipse | Mantenha explícitos sujeito, verbo e artigo, mesmo que a frase fique mais longa | Omitir palavras para economizar espaço ("Files not backed up will be lost" → ambíguo quanto a quais arquivos) |
| Mantenha a modalidade | "The request **may have** failed." continua "may have" | Promover uma ressalva a fato ("The request failed.") ou inventar uma certeza que a fonte não declarou |
| Limites de parágrafo | Um tema por parágrafo, ≤6 frases | Parágrafos com vários temas |
| Listas para sequências | Use uma lista numerada ou com marcadores para 3 ou mais passos ou condições | Enterrar uma sequência dentro de uma frase em prosa |

### Regras lexicais — apenas direção a seguir

| Regra | Fazer | Não fazer | Por que é mais fraca aqui |
|---|---|---|---|
| Uma palavra, um significado | Escolha um verbo para uma ação e reuse-o sempre (por exemplo, sempre "check", nunca misturar "check"/"verify"/"confirm" para a mesma ação) | Alternar sinônimos para a mesma ideia ao longo de um documento | Consistência dentro de um documento é verificável. Qual palavra é a *aprovada* não é, sem o dicionário. |
| Uma classe gramatical por palavra | "Apply oil to the valve" (oil = substantivo) | "Oil the valve" (oil = verbo) | Se "oil" é aprovado apenas como substantivo é um fato do dicionário. Prefira a forma substantiva quando as duas lerem igualmente bem. Não afirme conformidade. |
| Verbo, não substantivo (regra 3.7) | "Analyze the log." | "Perform an analysis of the log." — uma forma nominal de uma ação deixa a frase mais longa e esconde quem age | A regra 3.7 diz "use an **approved** verb to describe an action." Preferir a forma verbal é seguro em qualquer lugar. Saber qual verbo é o aprovado exige o dicionário. |
| Termos de domínio | Mantenha os substantivos e verbos técnicos necessários, mas defina-os uma vez se não forem inglês comum (o STE permite um glossário específico do projeto além do seu dicionário-base) | Usar jargão sem nunca defini-lo | A permissão de glossário é o STE real, mas o dicionário-base que ela estende está ausente. |

### Tempos simples — aplique com uma exceção

O STE permite infinitivo, imperativo, presente simples, passado simples, futuro simples e particípio passado como adjetivo. Ele exclui o present perfect e outras formas compostas: "we received the report", não "we have received the report".

Manuais de aeronave nunca precisam de present perfect, então a exclusão não custa nada ao padrão. Outros textos nem sempre têm essa sorte. "The job has completed" (e sua saída está disponível agora) e "the job completed" (em algum ponto do passado) são afirmações diferentes, e textos de status frequentemente precisam da primeira. **Quando a forma composta carrega uma informação que a forma simples não consegue — relevância atual, ou uma ressalva como em "may have failed" —, mantenha-a e sinalize a exceção.** Nos demais casos, siga a regra.

## Lista de verificação

Estes seis hábitos cobrem a maior parte do que torna o inglês escrito por máquinas difícil de interpretar. Cada um é mecânico: você pode apontar a palavra ou o sinal de pontuação exato que quebra a regra, sem nenhum juízo de valor. Verifique os seis antes de reescrever qualquer coisa.

1. **Rotação de sinônimos** — a mesma coisa recebe vários nomes em um documento ("the user", "the customer", "the client"). O leitor não consegue saber se são uma coisa só ou três. Correção: escolha um nome e use-o sempre.
2. **Empilhamento de ressalvas** — verbos auxiliares e qualificadores se acumulam até a frase não afirmar nada ("it is important to note that this may potentially help to improve"). Correção: afirme a tese, ou apague-a.
3. **Nominalização** — uma ação congelada em substantivo ("perform an analysis of", "provides assistance to"). Correção: use o verbo ("analyze", "helps").
4. **Adjetivos de marketing** — palavras que afirmam qualidade em vez de mostrá-la: seamless, robust, powerful, cutting-edge, effortless, blazing-fast. Correção: apague, ou troque pela medida que justifica a afirmação.
5. **Frases encadeadas** — várias ideias unidas por ponto e vírgula ou travessões. Correção: uma ideia por frase.
6. **Phrasal verbs leves** — spin up, reach out, dive into, kick off. Correção: use o verbo simples único (start, contact, read, begin).

## Processo

1. Escolha o modo (Strict ou STE-flavored). Diga qual apenas quando o usuário pedir a tabela de regras — veja Formato de saída.
2. Leia o texto de entrada uma vez para entender seu significado — não comece a reescrever antes de entender o que ele ainda precisa dizer depois.
3. Percorra-o frase por frase. Sinalize cada violação de regra das tabelas de Regras centrais de reescrita e cada hábito da Lista de verificação. No modo STE-flavored, sinalize as regras lexicais, mas não as imponha. Essa escolha é para a reescrita. O linter não tem modo flavored, e a rotação de sinônimos continua sendo um achado rígido. Passe `--disable synonym-rotation` para desativá-la. Para uma primeira passagem mecânica pelas regras estruturais, rode `scripts/ste-lint.py` (entrada padrão ou argumentos de arquivo; `--json` para saída estruturada). Ele verifica ponto e vírgula, comprimento de frase, phrasal verbs, nominalização, adjetivos de marketing, rotação de sinônimos, conjunção solta em itens de lista suportados, voz passiva e tempos compostos, e por design nunca sinaliza ressalvas ou modalidade. `--baseline N` tolera N violações rígidas (para adotar em documentos existentes); `--disable rule1,rule2` silencia regras nomeadas.
4. Reescreva cada frase sinalizada para corrigir a violação, preservando exatamente o significado original. Se uma reescrita perderia precisão necessária (uma condição de segurança, um qualificador de escopo, um número), mantenha a formulação mais longa e sinalize isso, em vez de simplificar silenciosamente.
   - **Confira a modalidade antes de se comprometer com uma reescrita.** Ressalvas ("may", "could", "sometimes", "is likely to") carregam a confiança do autor, e confiança é conteúdo. Uma frase mais curta que promove uma ressalva a fato não é uma simplificação — é uma afirmação diferente. Esta é a forma mais comum de uma reescrita STE bem-intencionada dar errado, porque ressalvas são exatamente o que um limite de comprimento tenta cortar.
   - Nunca adicione um fato que a fonte não declarou. Uma reescrita que fica melhor porque fornece uma causa, uma frequência ou um mecanismo deixou de ser uma reescrita.
5. Produza o texto reescrito (veja Formato de saída). Mantenha a escolha de modo e a análise de regras internas, a menos que o usuário tenha pedido para vê-las.
6. Se a entrada já estiver em conformidade, diga isso — não force mudanças em texto conforme.

## Formato de saída

**Padrão: o texto reescrito, e nada além disso.** A maioria dos chamadores quer um resultado que possam colar direto em uma descrição de ferramenta, uma string de erro ou um prompt. Imprima o texto simplificado sozinho. Não adicione um preâmbulo sobre esta skill, um anúncio de modo, uma contagem de violações, um resumo do que mudou, uma tabela de regras nem uma oferta de explicação ao final.

A única adição permitida: se o passo 4 manteve uma formulação mais longa de propósito, adicione uma única linha após o texto, prefixada com `Kept as-is:`, nomeando a expressão e a precisão que seria perdida. Omita a linha quando não houver nada a relatar.

**Sob pedido: a tabela de regras.** Quando o usuário pede para ver o raciocínio — "show the diff", "which rules did it break", "explain the changes", "before/after" —, produza esta tabela:

```markdown
| Rule violated | Original | Simplified |
|---|---|---|
| Present perfect tense | "We have received your request." | "We received your request." |
| Noun cluster (4+ words) | "the agent task queue priority handler" | "the handler that sets task-queue priority" |

Mode: Strict. 7 violations found.
```

Siga a tabela com uma linha de observação sobre qualquer coisa que você deliberadamente **não** simplificou, e por quê (geralmente: simplificar perderia precisão necessária).

## Limites

**Fará:**
- Reescrever texto ambíguo ou denso em frases curtas, de significado único e em voz ativa.
- Devolver apenas o texto reescrito por padrão, e nomear as regras aplicadas quando o usuário pedir.
- Preservar cada fato, condição e qualificador de escopo do original.
- Preservar a força de cada ressalva, e não acrescentar nenhuma afirmação que a fonte não fez.
- Sugerir uma entrada de glossário de uma linha para termos de domínio que devam permanecer.

**Não fará:**
- Reproduzir o dicionário oficial de cerca de 900 palavras da ASD como se o tivesse memorizado literalmente — sempre trate o download oficial como a fonte da verdade para a redação aprovada exata.
- Simplificar textos criativos, de marketing ou persuasivos, em que voz e nuance são o ponto.
- Descartar silenciosamente uma condição de segurança, exceção ou qualificador de escopo para encurtar uma frase — ela sinalizará o trade-off.
- Converter "may have failed" em "failed", ou "could be caused by X" em "X is the cause" — perder uma ressalva muda a afirmação.
- Garantir um documento STE em conformidade de grau aeroespacial ou de defesa. Esta é uma ferramenta de clareza de uso geral inspirada no STE, não uma ferramenta certificada de autoria STE.
- Tornar conteúdo fraco verdadeiro ou útil. O STE corrige a *forma* de um texto, não a sua substância. Um parágrafo vazio reescrito sob estas regras se torna um parágrafo vazio, limpo, curto e bem pontuado. Se o texto não tem nada a dizer, nenhuma reescrita resolve isso — diga isso em vez de polir.
- Encurtar além do ponto de clareza. Cortar palavras não é o objetivo. Remover a ambiguidade é o objetivo. Além de certo ponto, a compressão começa a custar tempo ao leitor em vez de economizá-lo, então pare quando a frase estiver inequívoca, não quando estiver mais curta.

## Recursos adicionais

- **`references/writing-rules.md`** — resumo mais completo das 9 seções de regras e da estrutura do dicionário, com citações ao padrão oficial e a fontes secundárias.
- **`examples/before-after.md`** — exemplos trabalhados: ilustrações de regras e exemplos de saída de agentes construídos para esta skill.
- **`scripts/ste-lint.py`** — linter determinístico, apenas com a biblioteca padrão, para as regras estruturais, incluindo conjunção solta em itens de lista suportados, mais uma verificação de rotação de sinônimos (um termo, um significado) limitada por arquivo. Sai com código 1 quando as violações rígidas excedem `--baseline` (padrão 0); achados consultivos (voz passiva, tempos compostos) nunca fazem a execução falhar; `--disable` silencia regras nomeadas. Nunca sinaliza ressalvas ou modalidade: elas são conteúdo, não estilo, e `--selftest` verifica que "may have failed" passa limpo.
