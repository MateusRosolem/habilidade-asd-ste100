---
name: asd-ste100
description: "Use quando um texto em português precisa ser interpretado sem um humano para resolver ambiguidades — descrições de ferramentas, mensagens de erro, instruções entre agentes, system prompts, relatórios de status — e uma interpretação errada tem custo real, ou quando o texto parece denso, cheio de ressalvas ou fácil de interpretar errado. Gatilhos: desambiguar, reescrita STE100, aplicar Simplified Technical English em português, português técnico simplificado, reescrita em linguagem simples, linguagem controlada, reescrever para que um agente não interprete errado. Não usar para textos criativos ou de marketing."
metadata:
  version: 0.5.0
---

# Simplified Technical English (ASD-STE100)

O ASD-STE100 é um padrão de linguagem controlada criado pela indústria aeroespacial e de defesa (ASD, a AeroSpace and Defense Industries Association of Europe) para impedir que técnicos de manutenção interpretem mal instruções em inglês. O padrão remove as duas maiores fontes de má interpretação: palavras com mais de um significado e frases com mais de uma estrutura possível.

Esta skill reaproveita essa mesma disciplina para outro leitor: um **agente de IA ou um sistema downstream** que precisa interpretar uma string em português — uma mensagem de erro, a descrição de uma ferramenta, uma instrução entre agentes, um relatório de status — sem um humano no circuito para resolver a ambiguidade. Se um técnico de manutenção pode ler uma frase de duas formas, um modelo de linguagem também pode.

## Adaptação para o português

O ASD-STE100 oficial é definido só para o inglês. Esta skill transpõe as regras estruturais (comprimento de frase, voz, uma instrução por frase, pontuação, tempos verbais) para o português, mantendo o mesmo princípio: uma palavra, um significado; uma estrutura por frase. Três limites de partida:

- **Não existe dicionário oficial em português.** As regras lexicais valem como direção a seguir, não como verificação contra uma lista aprovada.
- **Não há certificação.** Um texto reescrito por esta skill não é um texto STE certificado, nem em inglês nem em português.
- **As construções que o STE proíbe em inglês têm equivalentes próprios em português**, como as locuções com verbo-suporte, os tempos compostos e o gerundismo. São elas que a skill procura.

## Quando usar esta skill

- A saída de um agente (explicação, instrução, mensagem de log, descrição de ferramenta) parece densa, cheia de jargão ou ambígua.
- O texto será consumido por outro agente, por um pipeline de tradução ou por um leitor não nativo, e interpretar mal tem custo real.
- Você está escrevendo um prompt, uma mensagem de sistema ou uma descrição de ferramenta e quer remover a ambiguidade antes que um modelo a veja.
- Você quer uma comparação **antes/depois** mostrando exatamente qual regra foi violada e como a reescrita a corrige. Peça-a — a saída padrão é só o texto reescrito (veja Formato de saída).

Esta skill não serve para textos criativos ou de marketing — o STE é deliberadamente plano e literal. Não a aplique a textos em que voz, nuance ou persuasão são o ponto.

## Dois modos

Escolha um modo antes de reescrever. Se o usuário não disser qual, infira-o a partir do tipo de texto. Mantenha a escolha internamente, a menos que o usuário peça a tabela de regras (veja Formato de saída).

**Strict** — procedimentos, mensagens de erro, descrições de ferramentas e funções, instruções entre agentes, textos de segurança. Use-o em qualquer lugar onde uma leitura errada tem custo. Aplique todas as regras abaixo, incluindo os limites rígidos de comprimento e a disciplina de um significado por palavra.

**STE-flavored** — READMEs, descrições de PR, changelogs, prosa explicativa. Aplique integralmente as regras estruturais e trate as regras lexicais como consultivas (veja Regras centrais de reescrita para essa divisão). Na prática, isso significa manter os limites de comprimento de frase, voz ativa, tempos simples, nenhuma locução com verbo-suporte, nenhum gerundismo, nenhum ponto e vírgula, nenhuma nominalização e nenhum adjetivo de marketing, mas abandonar o bloqueio de um significado por palavra: a prosa precisa de alguma variedade, e uma reescrita estrita de prosa parece uma troca de personalidade em vez de um esclarecimento.

Os dois modos e a divisão estrutural/lexical são a mesma distinção vista de dois lados. A divisão diz quais regras esta skill consegue verificar sem o dicionário da ASD. Os modos dizem quais delas aplicar a um certo tipo de texto.

## Fonte e escopo

Esta skill codifica as **categorias de regras** do ASD-STE100 Issue 9 (jan. 2025): 53 regras de escrita distribuídas por 9 seções, cobrindo escolha de palavras, gramática, estrutura de frases e estilo, apoiadas por um dicionário de cerca de 900 palavras aprovadas (em inglês, um significado e uma classe gramatical cada) e cerca de 1.200 palavras a evitar, com substituições sugeridas. Veja `references/writing-rules.md` para o resumo completo das regras e as citações.

Ela **não** reproduz literalmente o dicionário de cerca de 900 palavras aprovadas da ASD. O ASD-STE100 é gratuito para obter, mas não é livre para redistribuir: a Issue 9, página 2, afirma que "no reproduction or publication of it, in whole or in part, shall be made without the written authority of an officer of ASD", e concede direitos gratuitos de reprodução apenas a oito categorias listadas de organizações (associações-membro da ASD/AIA/AIAC e suas empresas-membro e clientes, ministérios de defesa dos estados-membros, A4A, autoridades de aeronavegabilidade, e universidades e institutos de pesquisa para fins educacionais). Este projeto não está em nenhuma delas, então o dicionário fica fora deste repositório.

Em vez disso, esta skill aplica o *princípio subjacente* (escolha a palavra mais simples e comum disponível e use-a sempre do mesmo jeito), em vez de verificar contra uma lista fixa de palavras. Quando a redação exata aprovada pela ASD importa (por exemplo, em documentação real de manutenção de aeronaves), obtenha o padrão e confira palavra por palavra no dicionário real, que é em inglês. Para o português não há equivalente: a escolha de palavras em português é responsabilidade de quem revisa o texto. Solicite o padrão na [página oficial de downloads](https://www.asd-ste100.org/STE_downloads.html) — observe que se trata de um formulário que envia por e-mail um link, não de um download direto.

## Regras centrais de reescrita

As regras do STE se dividem em dois tipos, e esta skill só consegue entregar plenamente um deles. **Regras estruturais** são autocontidas: descrevem a forma da frase, e você pode aplicá-las apenas pela descrição. **Regras lexicais** são definidas inteiramente pelo dicionário oficial de cerca de 900 palavras, que esta skill deliberadamente não reproduz (veja Fonte e escopo). Sem esse dicionário, as regras lexicais se degradam de um padrão verificável para uma preferência por palavras simples.

Aplique as regras estruturais com confiança. Aplique as regras lexicais como uma direção a seguir, e diga isso em sua saída, em vez de sugerir uma conformidade com o dicionário que você não pode verificar.

### Regras estruturais — aplique estas

| Regra | Fazer | Não fazer |
|---|---|---|
| Voz ativa | "O agente apaga o arquivo." | "O arquivo é apagado (pelo agente)." ou a passiva sintética "Apaga-se o arquivo.", que esconde quem age — a menos que o agente seja realmente desconhecido ou irrelevante |
| Sem locuções com verbo-suporte (análogo da regra 9.3) | "Inicie o job." / "Use o cache." | "Dê início ao job." / "Faça uso do cache." / "Leve a cabo a migração." — a locução alonga a frase e dilui o verbo |
| Sem gerundismo | "Enviaremos o arquivo." | "Vamos estar enviando o arquivo." — um auxiliar a mais, um gerúndio e uma leitura de duração que quase nunca foi a intenção |
| Uma instrução por frase | "Abra o arquivo. Leia a linha 3." | "Abra o arquivo e leia a linha 3, depois verifique se corresponde." |
| Comprimento de frase | ≤20 palavras para instruções/procedimentos, ≤25 palavras para descrições | Frases longas, com orações compostas ou subordinadas. O português usa mais palavras que o inglês: uma frase no limite em inglês pode passar do limite em português, então divida-a |
| Sem ponto e vírgula (regra 8.1) | Divida em frases separadas | Qualquer ponto e vírgula — o STE proíbe o sinal por completo, não apenas como conector de orações. (A regra 8.1 permite todas as outras marcas de pontuação padrão. O travessão *não* é proibido pelo STE, embora muitas vezes indique uma frase que deveria ser dividida.) |
| Cadeias de complementos com "de" | Até 3 núcleos: "a válvula da bomba de combustível" | 4 ou mais: "o conjunto da válvula de entrada da bomba de combustível de alta pressão" |
| Sem elipse | Mantenha explícitos sujeito, verbo, artigo e pronomes relativos, mesmo que a frase fique mais longa | Omitir palavras para economizar espaço: "Arquivos sem backup e logs antigos serão apagados" — não se sabe se "sem backup" vale também para os logs |
| Mantenha a modalidade | "A requisição **pode ter falhado**." continua assim | Promover uma ressalva a fato: "A requisição falhou." — ou inventar uma certeza que a fonte não declarou |
| Limites de parágrafo | Um tema por parágrafo, ≤6 frases | Parágrafos com vários temas |
| Listas para sequências | Use uma lista numerada ou com marcadores para 3 ou mais passos ou condições | Enterrar uma sequência dentro de uma frase em prosa |

**Locuções com verbo-suporte.** Em inglês, o problema dos phrasal verbs é a partícula: o verbo com preposição ou advérbio tem um significado que as partes não preveem. Em português, o problema equivalente é a locução de verbo-suporte mais substantivo ("dar início a", "fazer uso de", "levar a cabo", "dar continuidade a"). Ela alonga a frase e dilui o verbo: "dar início ao job" diz o mesmo que "iniciar o job", com mais palavras e a ação escondida no substantivo.

### Regras lexicais — apenas direção a seguir

| Regra | Fazer | Não fazer | Por que é mais fraca aqui |
|---|---|---|---|
| Uma palavra, um significado | Escolha um verbo para uma ação e reuse-o sempre (por exemplo, sempre "verificar", nunca misturar "verificar", "conferir", "checar" ou "validar" para a mesma ação) | Alternar sinônimos para a mesma ideia ao longo de um documento | Consistência dentro de um documento é verificável. Qual palavra é a *aprovada* não é, sem o dicionário. |
| Uma classe gramatical por palavra | "Aplique um ajuste ao valor." (ajuste = substantivo) | "Ajuste o valor." (ajuste = verbo, imperativo de "ajustar") | Se "ajuste" é aprovado apenas como substantivo é um fato do dicionário. Prefira a forma substantiva quando as duas lerem igualmente bem. Não afirme conformidade. |
| Verbo, não substantivo (regra 3.7) | "Analise o log." | "Realize uma análise do log." — uma forma nominal de uma ação deixa a frase mais longa e esconde quem age | A regra 3.7 manda usar um verbo **aprovado** para descrever uma ação. Preferir a forma verbal é seguro em qualquer lugar. Saber qual verbo é o aprovado exige o dicionário. |
| Termos de domínio | Mantenha os substantivos e verbos técnicos necessários, mas defina-os uma vez se não forem palavras comuns do português (o STE permite um glossário específico do projeto além do seu dicionário-base) | Usar jargão sem nunca defini-lo | A permissão de glossário existe no STE real, mas o dicionário-base que ela estende está ausente. |

### Tempos simples — aplique com uma exceção

O STE permite infinitivo, imperativo, presente simples, passado simples, futuro simples e particípio passado como adjetivo. Ele exclui o present perfect e outras formas compostas. Em português, o equivalente são os tempos compostos com ter ou haver: "temos recebido" (perfeito composto) e "tínhamos recebido" (mais-que-perfeito composto). Prefira o pretérito perfeito simples: "recebemos".

Essa troca não é neutra. O perfeito composto português costuma indicar uma ação repetida ou contínua até agora ("temos recebido solicitações todos os dias"), e não um fato único já concluído. Isso é diferente do present perfect inglês, e por isso a forma composta em português costuma ser lida de forma errada: o leitor não sabe se o fato se repete, continua ou apenas aconteceu.

Manuais de aeronave nunca precisam de tempos compostos, então a exclusão não custa nada ao padrão. Textos de status às vezes precisam. **Quando a forma composta carrega uma informação que a forma simples não consegue — uma ação contínua até agora, ou uma ressalva como em "pode ter falhado" —, mantenha-a e sinalize a exceção.** Nos demais casos, siga a regra.

**Gerundismo** ("vamos estar enviando o arquivo") é a perífrase de auxiliar mais gerúndio que o português usa para o mesmo fim. Ela alonga a frase e cria uma leitura de duração que quase nunca é a intenção. Use o futuro simples ("enviaremos") ou o presente.

## Lista de verificação

Estes sete hábitos cobrem a maior parte do que torna o português escrito por máquinas difícil de interpretar. Cada um é mecânico: você pode apontar a palavra ou o sinal de pontuação exato que quebra a regra, sem nenhum juízo de valor. Verifique os sete antes de reescrever qualquer coisa.

1. **Rotação de sinônimos** — a mesma coisa recebe vários nomes em um documento ("o usuário", "o cliente", "o consumidor"). O leitor não consegue saber se são uma coisa só ou três. Correção: escolha um nome e use-o sempre.
2. **Empilhamento de ressalvas** — verbos auxiliares e qualificadores se acumulam até a frase não afirmar nada ("é importante ressaltar que isso pode potencialmente ajudar a melhorar"). Correção: afirme a tese, ou apague-a.
3. **Nominalização** — uma ação congelada em substantivo ("realizar uma análise de", "prestar assistência a"). Correção: use o verbo ("analisar", "ajudar").
4. **Adjetivos de marketing** — palavras que afirmam qualidade em vez de mostrá-la: robusto, poderoso, inovador, revolucionário, de ponta, sem esforço, ultrarrápido. Correção: apague, ou troque pela medida que justifica a afirmação.
5. **Frases encadeadas** — várias ideias unidas por ponto e vírgula ou travessões. Correção: uma ideia por frase.
6. **Locuções com verbo-suporte** — dar início a, fazer uso de, levar a cabo, dar continuidade a. Correção: use o verbo simples único (iniciar, usar, executar, continuar).
7. **Gerundismo** — "vamos estar enviando", "vou estar verificando". Correção: use o futuro simples ou o presente ("enviaremos", "verificarei").

## Processo

1. Escolha o modo (Strict ou STE-flavored). Diga qual apenas quando o usuário pedir a tabela de regras — veja Formato de saída.
2. Leia o texto de entrada uma vez para entender seu significado — não comece a reescrever antes de entender o que ele afirma e o que ainda falta dizer.
3. Percorra-o frase por frase. Sinalize cada violação de regra das tabelas de Regras centrais de reescrita e cada hábito da Lista de verificação. No modo STE-flavored, sinalize as regras lexicais, mas não as imponha. Essa escolha é para a reescrita. O linter não tem modo flavored, e a rotação de sinônimos continua sendo um achado rígido. Passe `--disable synonym-rotation` para desativá-la. Para uma primeira passagem mecânica pelas regras estruturais, rode `scripts/ste-lint.py` (entrada padrão ou argumentos de arquivo; `--json` para saída estruturada). Ele verifica ponto e vírgula (`semicolon`), comprimento de frase (`long-sentence`), locuções com verbo-suporte (`phrasal-verb`), nominalização (`nominalization`), adjetivos de marketing (`marketing-adjective`), gerundismo (`gerundismo`), rotação de sinônimos (`synonym-rotation`), conjunção solta ("e"/"ou") em itens de lista suportados (`dangling-conjunction`), voz passiva (`passive-voice`) e tempos compostos (`present-perfect`). Por design, nunca sinaliza ressalvas ou modalidade. `--baseline N` tolera N violações rígidas (para adotar em documentos existentes); `--disable rule1,rule2` silencia regras nomeadas.
4. Reescreva cada frase sinalizada para corrigir a violação, preservando exatamente o significado original. Se uma reescrita perderia precisão necessária (uma condição de segurança, um qualificador de escopo, um número), mantenha a formulação mais longa e sinalize isso, em vez de simplificar silenciosamente.
   - **Confira a modalidade antes de se comprometer com uma reescrita.** Ressalvas ("pode", "poderia", "às vezes", "provavelmente", "talvez") carregam a confiança do autor, e confiança é conteúdo. Uma frase mais curta que promove uma ressalva a fato não é uma simplificação — é uma afirmação diferente. Esta é a forma mais comum de uma reescrita STE bem-intencionada dar errado, porque ressalvas são exatamente o que um limite de comprimento tenta cortar.
   - Nunca adicione um fato que a fonte não declarou. Uma reescrita que fica melhor porque fornece uma causa, uma frequência ou um mecanismo deixou de ser uma reescrita.
5. Produza o texto reescrito (veja Formato de saída). Mantenha a escolha de modo e a análise de regras internas, a menos que o usuário tenha pedido para vê-las.
6. Se a entrada já estiver em conformidade, diga isso — não force mudanças em texto conforme.

## Formato de saída

**Padrão: o texto reescrito, e nada além disso.** A maioria dos chamadores quer um resultado que possam colar direto em uma descrição de ferramenta, uma string de erro ou um prompt. Imprima o texto simplificado sozinho. Não adicione um preâmbulo sobre esta skill, um anúncio de modo, uma contagem de violações, um resumo do que mudou, uma tabela de regras nem uma oferta de explicação ao final.

A única adição permitida: se o passo 4 manteve uma formulação mais longa de propósito, adicione uma única linha após o texto, prefixada com `Mantido como está:`, nomeando a expressão e a precisão que seria perdida. Omita a linha quando não houver nada a relatar.

**Sob pedido: a tabela de regras.** Quando o usuário pede para ver o raciocínio — "mostre o diff", "quais regras foram violadas", "explique as mudanças", "antes/depois" —, produza esta tabela:

```markdown
| Regra violada | Original | Simplificado |
|---|---|---|
| Tempo composto | "Temos recebido sua solicitação." | "Recebemos sua solicitação." |
| Cadeia de complementos (4+ núcleos) | "a válvula da bomba de combustível de alta pressão" | "a válvula da bomba de combustível. Essa bomba opera em alta pressão." |
| Locução com verbo-suporte | "Dê início ao job." | "Inicie o job." |
| Gerundismo | "Vamos estar enviando o arquivo." | "Enviaremos o arquivo." |
| Voz passiva | "O arquivo é apagado (pelo agente)." | "O agente apaga o arquivo." |
| Nominalização | "Realize uma análise do log." | "Analise o log." |
| Ponto e vírgula | "O job terminou; o relatório está pronto." | "O job terminou. O relatório está pronto." |

Modo: Strict. 7 violações encontradas.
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
- Converter "pode ter falhado" em "falhou", ou "pode ser causado por X" em "X é a causa" — perder uma ressalva muda a afirmação.
- Garantir um documento STE em conformidade de grau aeroespacial ou de defesa. Esta é uma ferramenta de clareza de uso geral inspirada no STE, não uma ferramenta certificada de autoria STE.
- Tornar conteúdo fraco verdadeiro ou útil. O STE corrige a *forma* de um texto, não a sua substância. Um parágrafo vazio reescrito sob estas regras se torna um parágrafo vazio, limpo, curto e bem pontuado. Se o texto não tem nada a dizer, nenhuma reescrita resolve isso — diga isso em vez de polir.
- Encurtar além do ponto de clareza. Cortar palavras não é o objetivo. Remover a ambiguidade é o objetivo. Além de certo ponto, a compressão começa a custar tempo ao leitor em vez de economizá-lo, então pare quando a frase estiver inequívoca, não quando estiver mais curta.

## Recursos adicionais

- **`references/writing-rules.md`** — resumo mais completo das 9 seções de regras e da estrutura do dicionário, com citações ao padrão oficial, uma seção de adaptação para o português e fontes secundárias.
- **`examples/before-after.md`** — exemplos trabalhados em português: ilustrações de regras e exemplos de saída de agentes construídos para esta skill.
- **`scripts/ste-lint.py`** — linter determinístico, apenas com a biblioteca padrão, para as regras estruturais em português, incluindo conjunção solta em itens de lista suportados, mais uma verificação de rotação de sinônimos (um termo, um significado) limitada por arquivo. Sai com código 1 quando as violações rígidas excedem `--baseline` (padrão 0); achados consultivos (voz passiva, tempos compostos) nunca fazem a execução falhar; `--disable` silencia regras nomeadas. Nunca sinaliza ressalvas ou modalidade: elas são conteúdo, não estilo, e `--selftest` verifica que "pode ter falhado" passa limpo.
