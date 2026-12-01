# Exemplos de antes e depois

## Parte 1 — Ilustrações de regras

Estas ilustrações mostram regras reais do ASD-STE100, extraídas de fontes secundárias públicas (veja `references/writing-rules.md`). São exemplos parafraseados da regra, não citações do próprio padrão. Os exemplos em português das linhas "Apenas tempo simples", "Sem locuções com verbo-suporte" e "Sem gerundismo" são adaptações desta skill, não regras do padrão.

| Regra | Antes | Depois | Por quê |
|---|---|---|---|
| Um significado por palavra | "Verifique o sistema." / "Confira as conexões." / "Valide o recebimento." | "Verifique se o sistema está correto." / "Verifique se as conexões estão corretas." / "Verifique se o recebimento chegou." | Três quase-sinônimos obrigam o leitor a adivinhar se significam a mesma ação. |
| Uma classe gramatical por palavra | "Ajuste o valor." | "Aplique um ajuste ao valor." | "Ajuste" é substantivo e também forma verbal (imperativo de "ajustar"). Se a palavra é aprovada apenas como substantivo, usá-la como verbo quebra a garantia de uma palavra, um papel. |
| Significado preciso do verbo | "Siga as instruções de segurança." | "Obedeça às instruções de segurança." | "Seguir" pode significar "vir depois", "acompanhar" ou "obedecer" — o STE escolhe o significado inequívoco. |
| Apenas tempo simples | "Temos recebido os relatórios técnicos da sede." | "Recebemos os relatórios técnicos da sede." | O perfeito composto acrescenta uma segunda leitura ("temos recebido — isso ainda acontece?") que o pretérito perfeito simples evita. |
| Verbo, não substantivo (regra 3.7) | "Realize uma inspeção do filtro." | "Inspecione o filtro." | A forma nominal esconde a ação e acrescenta um verbo de apoio ("realize") que não carrega significado. |
| Sem locuções com verbo-suporte (análogo da regra 9.3) | "Dê início à remoção do painel de acesso." | "Remova o painel de acesso." | "Dê início à remoção" alonga a frase e dilui o verbo; "remova" diz a mesma ação com uma palavra. |
| Sem gerundismo | "Vamos estar enviando o relatório." | "Enviaremos o relatório." | "Vamos estar enviando" acrescenta um auxiliar e uma leitura de duração que o futuro simples não tem. |

## Parte 2 — Aplicado à saída de agentes

Estes são exemplos originais construídos para o caso de uso real desta skill: reescrever a saída de agentes de IA para que outro agente, uma camada de tradução ou um leitor não nativo possa interpretá-la sem ambiguidade. São ilustrações, não citações de nenhum sistema real.

As contagens de palavras abaixo são tokens separados por espaço em branco (`text.split()`), sem contar a pontuação separadamente. Um tokenizador diferente produzirá um número diferente.

### Exemplo A — Descrição de ferramenta

**Antes:**
> Esta ferramenta vai tentar sincronizar o estado entre os diversos backends que têm sido configurados, e, se um conflito for detectado, ela pode resolvê-lo automaticamente, dependendo da estratégia que foi definida, ou, caso contrário, vai exibir o conflito para revisão manual.

**Violações identificadas:**
- Duas instruções em uma frase (sincronizar + resolver ou exibir).
- Tempo composto nas orações relativas ("têm sido configurados") e voz passiva ("foi definida").
- 41 palavras, acima do limite de 25 palavras para descrições.

Observe o que *não* foi sinalizado: "vai tentar" e "pode resolver". São ressalvas, não violações. A ferramenta não tem garantia de sucesso, e a reescrita também não pode prometer isso.

**Depois:**
> A ferramenta tenta sincronizar o estado entre os backends configurados. Se encontrar um conflito, ela lê a estratégia configurada. Se a estratégia permitir a resolução automática, a ferramenta pode resolver o conflito sem a intervenção do usuário. Se a ferramenta não resolver o conflito, ela informa o conflito para revisão manual.

A última frase se ramifica conforme o conflito foi resolvido, e não conforme o que a estratégia permite. Isso é o que "ou, caso contrário" significava no original: a alternativa cobre uma resolução permitida que, ainda assim, não aconteceu.

### Exemplo B — Mensagem de erro

**Antes:**
> Um erro pode ter ocorrido ao processar sua solicitação devido a uma possível incompatibilidade no formato de dados esperado, o que poderia ser causado por uma versão desatualizada do cliente.

**Violações identificadas:**
- Uma frase carregando três afirmações separadas (ocorreu um erro, uma incompatibilidade de formato, uma versão de cliente desatualizada).
- 30 palavras, acima do limite de 25 palavras para descrições.

Não sinalizados: "pode ter ocorrido" e "poderia ser causado". A mensagem é escrita por um sistema que não sabe o que deu errado. Ambas as ressalvas são um relato preciso dessa ignorância.

**Depois:**
> Sua solicitação pode ter falhado. A causa pode ser um formato de dados que não corresponde ao que o servidor espera. Um cliente desatualizado pode causar essa incompatibilidade. Verifique a versão do seu cliente.

**Este exemplo é a razão de existir da regra de modalidade.** Uma versão anterior deste arquivo reescreveu a primeira frase como "A solicitação falhou", e a terceira como "um cliente desatualizado **é a causa mais comum**". Ambas leem melhor. Ambas estão erradas: a primeira afirma uma falha que o sistema apenas suspeita, e a segunda inventa uma afirmação de frequência que não aparece na entrada. Uma reescrita que fornece uma causa, uma frequência ou um mecanismo deixou de ser uma reescrita.

Observe também que "pode ter falhado" mantém uma forma verbal composta que a regra de tempo simples removeria de outra forma. **Quando a regra de tempo e a regra de modalidade entram em conflito, a modalidade vence** — eliminar o "ter" aqui apagaria a incerteza junto com o tempo composto.

### Exemplo C — Instrução entre agentes

**Antes:**
> Assim que o job a montante tiver concluído e nenhum erro tiver sido lançado, o agente a jusante deve prosseguir e consumir o artefato de saída, embora seja importante notar que artefatos parciais às vezes são gerados em condições de timeout.

**Violações identificadas:**
- Tempo composto ("tiver concluído", "tiver sido lançado") e encadeamento de orações subordinadas ("Assim que...", "embora...").
- Uma frase, três fatos separados (condição de conclusão, próxima ação, alerta sobre um caso de borda).
- 41 palavras, acima do limite de 20 palavras para instruções.

**Depois:**
> Aguarde até que o job a montante termine sem erros. Depois, leia o artefato de saída. Atenção: um timeout pode gerar um artefato parcial. Verifique se o artefato está completo antes de usá-lo.

Duas decisões deliberadas que vale declarar em vez de esconder:
- "deve prosseguir e consumir" virou o imperativo "leia". O STE permite isso em instruções, em que uma recomendação dirigida ao agente executor é um comando. Não faça o mesmo movimento em texto descritivo.
- A última frase é **nova**. O original alertava sobre artefatos parciais sem dizer o que fazer a respeito. Acrescentar a verificação torna o alerta acionável, mas é conteúdo acrescentado, então está sinalizado aqui em vez de ser apresentado como reescrita. Se o silêncio da fonte foi deliberado, apague a frase.

### Exemplo D — Prosa de README (modo STE-flavored)

**Antes:**
> Nossa camada de cache foi projetada para se encaixar perfeitamente na sua stack atual, com atrito mínimo e sem dependência de fornecedor; ela aproveita a similaridade semântica para reduzir drasticamente as falhas de cache que tradicionalmente afetam as cargas de trabalho com LLMs.

**Violações identificadas:**
- Adjetivos de marketing e afirmações sem medição ("perfeitamente", "atrito mínimo", "drasticamente").
- Ponto e vírgula unindo duas ideias separadas.
- Linguagem vaga e pouco verificável ("foi projetada para se encaixar", "aproveita").
- 43 palavras, acima do limite de 25 palavras para descrições.

**Depois:**
> Projetamos nossa camada de cache para se encaixar na sua stack atual, sem dependência de fornecedor. Ela usa similaridade semântica para reduzir as falhas de cache, um problema antigo nas cargas de trabalho com LLMs.

O modo STE-flavored não impôs um termo fixo por conceito. Ainda assim, cortou os adjetivos de marketing, o ponto e vírgula e o comprimento. Manteve a ideia de meta de projeto ("projetamos ... para"), porque a entrada declara uma meta, não um resultado.

Uma versão anterior deste arquivo acrescentou dois fatos. Dizia que um cache normal casa requisições pelo texto exato. Também dizia que este cache não armazena dados fora da sua stack. A entrada não afirma nenhum dos dois. Uma reescrita que acrescenta um fato deixa de ser uma reescrita.

## Como ler estes exemplos

A Parte 1 mostra as regras reais em que esta skill se baseia, e as adaptações em português. A Parte 2 mostra a transposição: a mesma disciplina — um significado por palavra, voz ativa, tempo simples, uma instrução por frase, condições explícitas em vez de orações subordinadas enterradas — torna o texto de máquina para máquina mais seguro de interpretar, não apenas manuais de aeronaves.
