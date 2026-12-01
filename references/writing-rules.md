# Regras de escrita do ASD-STE100 — resumo e fontes

Este arquivo resume a descrição pública e oficial do ASD-STE100 (Simplified Technical English). Ele parafraseia *categorias* de regras. Não reproduz o texto do padrão nem seu dicionário de cerca de 900 palavras, palavra por palavra. Para o documento autoritativo, solicite o download gratuito no site oficial.

## O que é o ASD-STE100

O ASD-STE100 é uma linguagem natural controlada, lançada pela primeira vez em 1986 (como AECMA Document PSC-85-16598) pelo que hoje é a ASD (AeroSpace and Defense Industries Association of Europe). Foi criada a pedido de companhias aéreas europeias — a maioria com equipes de falantes não nativos de inglês — que precisavam de documentação de manutenção que não pudesse ser mal interpretada, porque uma instrução mal interpretada em uma aeronave pode matar pessoas. O padrão é mantido pelo Simplified Technical English Maintenance Group (STEMG) e é gratuito para download desde a Issue 6 (2013). A edição atual é a Issue 9 (janeiro de 2025).

## Estrutura

- **53 regras de escrita distribuídas em 9 seções**, cobrindo escolha de palavras, gramática, estrutura de frases e estilo.
- **Um dicionário** de cerca de 900 palavras aprovadas, cada uma restrita a um significado e a uma classe gramatical, mais cerca de 1.200 palavras a evitar, com substituições sugeridas.
- **Uma permissão de terminologia**: as organizações podem definir seu próprio dicionário de substantivos e verbos técnicos aprovados, além das cerca de 900 palavras-base, para vocabulário específico de domínio que o dicionário-base não cobre.

## Categorias de regras (parafraseadas)

**Escolha de palavras**
- Use palavras aprovadas somente no significado e na classe gramatical aprovados.
- Cada palavra corresponde a exatamente um significado — não dependa do contexto para desambiguar uma palavra com vários sentidos no dicionário.
- Prefira a palavra mais simples, curta e comum a um sinônimo formal ou raro.
- Use um verbo aprovado para uma ação, não um substantivo derivado desse verbo (regra 3.7).
- Não crie phrasal verbs juntando um verbo e uma preposição (regra 9.3). O significado deles não é previsível a partir das partes, e tanto leitores não nativos quanto sistemas de tradução os processam mal.

**Formas verbais**
- Formas permitidas: infinitivo, imperativo, presente simples, passado simples, futuro simples e particípio passado usado somente como adjetivo.
- Sem present perfect, past perfect nem outras construções compostas ou auxiliares. "We have received" não é permitido. "We received" é permitido.
- Formas em "-ing" são permitidas somente como substantivo técnico, ou como parte de um substantivo técnico, não como forma verbal.

**Voz**
- A voz ativa é obrigatória em procedimentos e instruções.
- A voz passiva só é permitida em texto descritivo, e somente quando o agente que realiza a ação é realmente desconhecido ou irrelevante para o leitor.

**Estrutura de frases**
- Uma instrução por frase.
- No máximo cerca de 20 palavras por frase em procedimentos e instruções. No máximo cerca de 25 palavras em texto descritivo.
- Não omita partes da frase (verbo, sujeito, artigo) só para encurtá-la — o padrão alerta explicitamente que isso cria ambiguidade em vez de clareza.
- Pilhas de substantivos (sequências de substantivos empilhados como modificador) são limitadas a 3 palavras.
- Ponto e vírgula não é permitido de forma alguma (regra 8.1). Em tradução livre, o padrão diz: pode-se usar todas as marcas de pontuação padrão do inglês, menos o ponto e vírgula. Citação original: "You can use all standard English punctuation marks but not the semicolon (;)." Escreva frases separadas. Todas as outras marcas padrão, inclusive o travessão, continuam permitidas.

**Parágrafos e estrutura de documento**
- Um tema por parágrafo.
- No máximo cerca de 6 frases por parágrafo.
- Use listas verticais (numeradas ou com marcadores) para sequências, condições ou enumerações complexas, em vez de enterrá-las na prosa.

**Instruções de segurança**
- Instruções críticas de segurança devem começar com um comando ou uma condição claros, e não ficar enterradas no meio de uma frase.

## Por que esta skill reaproveita o STE para a saída de agentes

O STE foi criado para eliminar a ambiguidade de um leitor que não pode fazer uma pergunta de acompanhamento — um técnico no pátio, trabalhando a partir de um manual, sem autor disponível para consultar. Um agente de IA que interpreta a saída de outro agente, a descrição de uma ferramenta ou uma mensagem de sistema está na mesma situação: não há canal de volta para resolver "esta frase na voz passiva significa que o chamador faz X, ou que o chamado faz X?". O mesmo conjunto de regras que protege um mecânico de aviação de uma especificação de torque mal interpretada protege um agente downstream de uma instrução mal interpretada.

## Adaptação para o português

Esta seção **não faz parte do padrão ASD-STE100**. É uma adaptação desta skill: o padrão só define o inglês, e não há dicionário oficial em português nem certificação. A tabela transpõe cada regra estrutural para a construção equivalente do português, com um exemplo. As regras lexicais continuam sendo uma direção a seguir (veja SKILL.md).

| Regra do STE (inglês) | Equivalente em português | Exemplo |
|---|---|---|
| Phrasal verbs (regra 9.3) | Locuções com verbo-suporte (dar início a, fazer uso de, levar a cabo, dar continuidade a): use o verbo simples | "Dê início ao job." → "Inicie o job." |
| Present perfect (formas compostas) | Tempos compostos com ter ou haver (perfeito e mais-que-perfeito compostos): use o pretérito perfeito simples, salvo quando a forma composta carrega informação, como uma ação contínua até agora ou uma ressalva | "Temos recebido sua solicitação." → "Recebemos sua solicitação." |
| Formas em -ing | Gerúndio e gerundismo (auxiliar mais gerúndio, como "vamos estar enviando"): use o futuro simples ou o presente | "Vamos estar enviando o arquivo." → "Enviaremos o arquivo." |
| Voz passiva | Passiva analítica (ser mais particípio) e sintética (com -se): as duas escondem quem age; use a voz ativa | "O arquivo é apagado (pelo agente)." / "Apaga-se o arquivo." → "O agente apaga o arquivo." |
| Pilhas de substantivos (noun clusters) | Cadeias de complementos com "de": até 3 núcleos; a informação extra vai em outra frase | "a válvula da bomba de combustível de alta pressão" → "a válvula da bomba de combustível. Essa bomba opera em alta pressão." |
| Artigos e elipse | Mantenha artigos, sujeito, verbo e pronomes relativos explícitos | "Arquivos sem backup serão perdidos." → "Os arquivos sem backup serão perdidos." |
| Ponto e vírgula (regra 8.1) | Frases separadas, como no padrão | "O job terminou; o relatório está pronto." → "O job terminou. O relatório está pronto." |

A citação original da regra 8.1, em inglês, continua na seção "Estrutura de frases" acima, por ser a redação do padrão.

## Fontes

- [Site oficial do ASD-STE100](https://www.asd-ste100.org/)
- [ASD-STE100 — Sobre o STE](https://www.asd-ste100.org/about_STE.html)
- [ASD Europe — Simplified Technical English](https://www.asd-europe.org/standards-specifications/simplified-technical-english/)
- [Simplified Technical English — Wikipédia](https://en.wikipedia.org/wiki/Simplified_Technical_English)
- [TechScribe — ASD-STE100 Simplified Technical English](https://www.techscribe.co.uk/techw/asd-simplified-technical-english.htm)
- [SKYbrary — Simplified Technical English (STE)](https://skybrary.aero/articles/simplified-technical-english-ste)
