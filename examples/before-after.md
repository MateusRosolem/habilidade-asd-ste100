# Exemplos de antes e depois

## Parte 1 — Ilustrações de regras

Estas ilustrações mostram regras reais do ASD-STE100, extraídas de fontes secundárias públicas (veja `references/writing-rules.md`). São exemplos parafraseados da regra, não citações do próprio padrão.

| Regra | Antes | Depois | Por quê |
|---|---|---|---|
| Um significado por palavra | "Verify the system." / "Check the connections." / "Confirm receipt." | "Make sure the system is correct." / "Make sure the connections are correct." / "Make sure that the receipt arrived." | Três quase-sinônimos obrigam o leitor a adivinhar se significam a mesma ação. |
| Uma classe gramatical por palavra | "Oil the valve." | "Apply oil to the valve." | Se "oil" é aprovado apenas como substantivo, usá-lo como verbo quebra a garantia de uma palavra, um papel. |
| Significado preciso do verbo | "Follow the safety instructions." | "Obey the safety instructions." | "Follow" pode significar "vir depois" ou "obedecer" — o STE escolhe o significado inequívoco. |
| Apenas tempo simples | "We have received the technical reports from HQ." | "We received the technical reports from HQ." | O present perfect acrescenta uma segunda leitura ("received, e isso ainda é relevante agora?") que o passado simples evita. |
| Verbo, não substantivo | "Perform an inspection of the filter." | "Inspect the filter." | A forma nominal esconde a ação e acrescenta um verbo de apoio que não carrega significado. |
| Sem phrasal verbs | "Take off the access panel." | "Remove the access panel." | "Take off" também significa "decolar" e "deduzir" — as duas palavras juntas não preveem o significado. |

## Parte 2 — Aplicado à saída de agentes

Estes são exemplos originais construídos para o caso de uso real desta skill: reescrever a saída de agentes de IA para que outro agente, uma camada de tradução ou um leitor não nativo possa interpretá-la sem ambiguidade. São ilustrações, não citações de nenhum sistema real.

As contagens de palavras abaixo são tokens separados por espaço em branco (`text.split()`), sem contar a pontuação separadamente. Um tokenizador diferente produzirá um número diferente.

### Exemplo A — Descrição de ferramenta

**Antes:**
> This tool will attempt to synchronize state across the various backends that have been configured, and if a conflict is detected it may resolve it automatically depending on the strategy that has been set, or otherwise it will surface the conflict for manual review.

**Violações identificadas:**
- Duas instruções em uma frase (sincronizar + resolver/sinalizar).
- Present perfect nas orações relativas ("have been configured", "has been set").
- 44 palavras, muito acima do limite de 25 palavras para descrições.

Observe o que *não* foi sinalizado: "will attempt to" e "may resolve". São ressalvas, não violações. A ferramenta não tem garantia de sucesso, e a reescrita também não pode prometer isso.

**Depois:**
> The tool tries to synchronize state across the configured backends. If it finds a conflict, it reads the configured strategy. If the strategy allows automatic resolution, the tool may resolve the conflict without a user. If the tool does not resolve the conflict, it reports the conflict for manual review.

A última frase se ramifica conforme o conflito foi resolvido, e não conforme o que a estratégia permite. Isso é o que "or otherwise" significava no original: a alternativa cobre uma resolução permitida que, ainda assim, não aconteceu.

### Exemplo B — Mensagem de erro

**Antes:**
> An error may have occurred while processing your request due to a possible mismatch in the expected data format, which could be caused by an outdated client version.

**Violações identificadas:**
- Uma frase carregando três afirmações separadas (ocorreu um erro, uma incompatibilidade de formato, uma versão de cliente).
- 28 palavras, acima do limite para descrições.

Não sinalizados: "may have occurred" e "could be caused by". A mensagem é escrita por um sistema que não sabe o que deu errado. Ambas as ressalvas são um relato preciso dessa ignorância.

**Depois:**
> Your request may have failed. The cause may be a data format that does not match what the server expects. An outdated client can cause this mismatch. Check your client version.

**Este exemplo é a razão de existir da regra de modalidade.** Uma versão anterior deste arquivo reescreveu a primeira frase como "The request failed", e a terceira como "an outdated client **is the most common cause**". Ambas leem melhor. Ambas estão erradas: a primeira afirma uma falha que o sistema apenas suspeita, e a segunda inventa uma afirmação de frequência que não aparece na entrada. Uma reescrita que fornece uma causa, uma frequência ou um mecanismo deixou de ser uma reescrita.

Observe também que "may have failed" mantém uma forma verbal composta que a regra de tempo simples removeria de outra forma. **Quando a regra de tempo e a regra de modalidade entram em conflito, a modalidade vence** — eliminar o auxiliar aqui apagaria a incerteza junto com o tempo verbal.

### Exemplo C — Instrução entre agentes

**Antes:**
> Once the upstream job has completed and assuming no errors were raised, the downstream agent should proceed to consume the output artifact, though it is worth noting that partial artifacts are sometimes produced under timeout conditions.

**Violações identificadas:**
- Present perfect ("has completed") e encadeamento de orações subordinadas ("assuming...", "though it is worth noting...").
- Uma frase, três fatos separados (condição de conclusão, próxima ação, alerta sobre um caso de borda).
- 36 palavras, acima do limite de 20 palavras para instruções.

**Depois:**
> Wait for the upstream job to finish with no errors. Then read the output artifact. Warning: a timeout can produce a partial artifact. Check that the artifact is complete before you use it.

Duas decisões deliberadas que vale declarar em vez de esconder:
- "should proceed to consume" virou o imperativo "read". O STE permite isso em instruções, em que uma recomendação dirigida ao agente executor é um comando. Não faça o mesmo movimento em texto descritivo.
- A última frase é **nova**. O original alertava sobre artefatos parciais sem dizer o que fazer a respeito. Acrescentar a verificação torna o alerta acionável, mas é conteúdo acrescentado, então está sinalizado aqui em vez de ser apresentado como reescrita. Se o silêncio da fonte foi deliberado, apague a frase.

### Exemplo D — Prosa de README (modo STE-flavored)

**Antes:**
> Our caching layer is designed to slot seamlessly into your existing stack with minimal friction and no vendor lock-in; it leverages semantic similarity to dramatically reduce the cache misses that traditionally plague LLM workloads.

**Violações identificadas:**
- Adjetivos de marketing e afirmações sem medição ("seamlessly", "minimal friction", "dramatically").
- Ponto e vírgula unindo duas ideias separadas.
- Nominalização e linguagem vaga ("is designed to slot into", "leverages").
- 34 palavras, acima do limite de 25 palavras para descrições.

**Depois:**
> We designed our cache layer to fit into your current stack without vendor lock-in. It uses semantic similarity to reduce cache misses, a long-standing problem for LLM workloads.

O modo STE-flavored não impôs um termo fixo por conceito. Ainda assim, cortou os adjetivos de marketing, o ponto e vírgula e o comprimento. Manteve "designed to", porque a entrada declara uma meta de projeto, não um resultado.

Uma versão anterior deste arquivo acrescentou dois fatos. Dizia que um cache normal casa requisições pelo texto exato. Também dizia que este cache não armazena dados fora da sua stack. A entrada não afirma nenhum dos dois. Uma reescrita que acrescenta um fato deixa de ser uma reescrita.

## Como ler estes exemplos

A Parte 1 mostra as regras reais em que esta skill se baseia. A Parte 2 mostra a transposição: a mesma disciplina — um significado por palavra, voz ativa, tempo simples, uma instrução por frase, condições explícitas em vez de orações subordinadas enterradas — torna o texto de máquina para máquina e entre idiomas mais seguro de interpretar, não apenas manuais de aeronaves.
