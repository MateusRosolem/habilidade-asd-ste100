# Skill ASD-STE100 — Simplified Technical English para saídas de agentes em português

> **Nota:** esta é uma bifurcação (fork) de [danyuchn/asd-ste100-skill](https://github.com/danyuchn/asd-ste100-skill), adaptada para reescrever textos em português (pt-BR). Os créditos do projeto original são de [danyuchn](https://github.com/danyuchn).

Uma skill do Claude Code que reescreve textos densos e ambíguos em português pelos princípios do [ASD-STE100 Simplified Technical English](https://www.asd-ste100.org/) (STE) — o padrão de linguagem controlada que a indústria aeroespacial e de defesa criou para que as instruções de manutenção de aeronaves não possam ser mal interpretadas. O padrão é definido só para o inglês; a skill transpõe as regras estruturais para o português.

Esta skill reaproveita essa mesma disciplina para outro leitor: um **agente de IA** que interpreta a saída de outro agente, a descrição de uma ferramenta, uma mensagem de erro ou uma instrução entre agentes, sem nenhum humano no circuito para resolver a ambiguidade.

## Por que STE, e por que para agentes

O STE existe porque uma instrução mal interpretada em uma aeronave pode matar pessoas, e os leitores previstos muitas vezes não eram falantes nativos de inglês, sem nenhum autor disponível para esclarecer dúvidas. A solução do padrão: um significado por palavra, voz ativa, tempos simples, uma instrução por frase, frases curtas e nenhuma palavra omitida.

Um agente LLM que interpreta a saída de outro agente está em uma posição muito parecida — sem canal de volta, sem como perguntar "você quis dizer X ou Y?". As mesmas regras que impedem um mecânico de interpretar mal uma especificação de torque impedem um agente downstream de interpretar mal a descrição de uma ferramenta ou uma mensagem entre agentes.

## Antes / Depois

| Antes | Depois |
|---|---|
| "Esta ferramenta vai tentar sincronizar o estado entre os diversos backends que têm sido configurados, e, se um conflito for detectado, ela pode resolvê-lo automaticamente, dependendo da estratégia que foi definida, ou, caso contrário, vai exibir o conflito para revisão manual." | "A ferramenta tenta sincronizar o estado entre os backends configurados. Se encontrar um conflito, ela lê a estratégia configurada. Se a estratégia permitir a resolução automática, a ferramenta pode resolver o conflito sem a intervenção do usuário. Se a ferramenta não resolver o conflito, ela informa o conflito para revisão manual." |
| "Um erro pode ter ocorrido ao processar sua solicitação devido a uma possível incompatibilidade no formato de dados esperado, o que poderia ser causado por uma versão desatualizada do cliente." | "Sua solicitação pode ter falhado. A causa pode ser um formato de dados que não corresponde ao que o servidor espera. Um cliente desatualizado pode causar essa incompatibilidade. Verifique a versão do seu cliente." |

Mais exemplos, incluindo ilustrações das regras do STE adaptadas ao português, estão em [`examples/before-after.md`](examples/before-after.md).

## O que esta skill faz

1. Escolhe um modo. **Strict** cobre procedimentos, mensagens de erro e descrições de ferramentas. **STE-flavored** cobre READMEs, descrições de PR e prosa explicativa. O modo STE-flavored mantém a disciplina de frases, mas não o bloqueio de vocabulário fixo.
2. Lê o texto de entrada em português para entender seu significado.
3. Sinaliza cada violação de regra, frase por frase: escolha de palavra ambígua, tempo composto, voz passiva com agente incerto, frases com várias instruções, cadeias longas de complementos com "de", palavras omitidas, frases acima do limite de comprimento, locuções com verbo-suporte, ações nominalizadas, gerundismo, ponto e vírgula, empilhamento de ressalvas e adjetivos de marketing.
4. Reescreve cada frase sinalizada — sem descartar nenhum fato, condição ou qualificador de escopo do original. Se uma formulação mais curta perderia precisão necessária, mantém a formulação mais longa e sinaliza o trade-off em vez de simplificar silenciosamente.
5. Devolve o texto reescrito sozinho — sem preâmbulo, sem anúncio de modo, sem resumo das mudanças — mais uma linha `Kept as-is:` quando deixou algo deliberadamente sem simplificar.

Peça o raciocínio ("mostre o diff", "quais regras foram violadas") e ela devolve uma tabela antes/depois que nomeia cada regra.

As regras estruturais que ela verifica são mecânicas — você pode apontar a palavra ou o sinal de pontuação que quebra cada uma. As regras que dependem do dicionário da ASD são sinalizadas como consultivas, e não impostas, e as regras que exigem julgamento ficam com você.

O linter verifica apenas padrões estruturais. Ele não compara o texto original com a reescrita, não verifica se a força de um requisito permaneceu a mesma, nem prova que a reescrita preservou o significado. Um resultado sem violações significa que as verificações estruturais configuradas não encontraram problemas.

O linter determinístico verifica ponto e vírgula (`semicolon`), comprimento de frase (`long-sentence`), locuções com verbo-suporte (`phrasal-verb`), nominalizações (`nominalization`), adjetivos de marketing (`marketing-adjective`), gerundismo (`gerundismo`), voz passiva (`passive-voice`), tempos compostos (`present-perfect`), rotação de sinônimos (`synonym-rotation`) e conjunções soltas em itens de lista suportados (`dangling-conjunction`). Ele não verifica o comprimento de cadeias de complementos com "de" (isso exige marcação de classes gramaticais) e não conhece locuções fora da sua lista, então uma locução que não está nela passa. Nunca sinaliza ressalvas ou modalidade.

Para a verificação de comprimento de frase, uma palavra é um token separado por espaço em branco que tem pelo menos uma letra ou um dígito. Código inline entre crases simples, marcadores de lista, marcadores de citação e pontuação solta, como um travessão com espaços, não são palavras.

A prosa do próprio repositório não passa limpa no linter: as tabelas de regras citam os padrões que proíbem, e algumas frases são longas. Rode `python scripts/ste-lint.py --baseline 64 SKILL.md` e leia os achados como exemplos, não como defeitos.

A regra de conjunção solta verifica marcadores de lista no início de uma linha, com zero a três espaços à esquerda e espaços ASCII após o marcador. Ela suporta marcadores não ordenados `-`, `*` e `+`, e marcadores numéricos ordenados que terminam em `.` ou `)`, como `1.` ou `1)`. Verifica linhas de continuação indentadas até a última linha significativa. Não analisa listas dentro de citações, continuação preguiçosa (lazy continuation) nem a semântica completa de listas aninhadas. Uma linha isolada com quatro ou mais espaços à esquerda não é tratada como marcador de lista. Dentro de um item de lista ativo, o recuo na coluna de conteúdo calculada é tratado como texto de continuação. A detecção de cercas segue o CommonMark para citações e para a própria cerca. Uma cerca abre com três ou mais crases ou tis, também dentro de uma citação. Ela fecha com uma sequência do mesmo caractere, de pelo menos o mesmo tamanho, e somente espaços ou tabulações depois. Uma cerca dentro de uma citação fecha quando a citação termina. Em um bloco HTML, uma linha com `>` é texto e não abre cerca. Um bloco HTML começa com uma tag de bloco, como `<div>`, ou com uma tag completa sozinha em sua linha, que não continua um parágrafo. Uma tag HTML inline, como `<span>`, em uma linha de texto não inicia bloco HTML. Na passagem principal, nenhuma cerca abre em um bloco HTML, em nenhuma profundidade de citação. Um bloco HTML também pode estar em uma citação, e termina quando a citação termina. A passagem de conjunção solta também acompanha blocos HTML, dentro de um item de lista e também na linha de um marcador de lista. Em um bloco HTML, nenhuma cerca abre. Uma linha com menos recuo que o item encerra o item e o bloco HTML nele. No GitHub, um bloco `<pre>` contém código, e um comentário ou um bloco `<?`, `<!X` ou CDATA contém texto oculto. Se um desses blocos ocupa várias linhas, suas linhas antes da última não são texto de item, e nenhum item de lista começa ali. Um comentário aberto em um item de lista oculta o texto até `-->`, também sobre os próximos itens, e o texto após `-->` se une ao item. O GitHub faz o mesmo. Fora dos itens de lista, nenhum item começa em um bloco HTML. Em um item de lista, o texto de outro bloco HTML, como um bloco `<div>`, é texto do item com suas tags. O GitHub também mostra o texto de blocos `<script>`, `<style>` ou `<textarea>`, porque escapa essas tags. Um marcador de lista ali inicia um item, e o bloco continua nesse item, então uma linha de cerca nele ainda é texto. Esta passagem não acompanha um bloco HTML em uma citação. A passagem principal aceita uma cerca em qualquer recuo. Também aceita uma linha de fechamento de cerca até três colunas mais profunda que a cerca de abertura, inclusive no nível superior. A passagem principal detecta uma cerca na linha de um marcador de lista. O marcador tem no máximo três espaços à esquerda, e um espaço ou uma tabulação o segue. A linha de fechamento fecha essa cerca. Em seguida, a passagem principal lê o texto após a cerca. A passagem de conjunção solta detecta essa cerca, também após uma tabulação. Também detecta uma cerca em um item vazio. Essa cerca termina quando o item termina. Depois de uma cerca em linha de marcador, cercas posteriores em itens de lista também terminam quando seus itens terminam. Antes disso, uma cerca em um item de lista pode continuar após o fim do item.

O fixture intencionalmente inválido `examples/linter-edge-cases.md` demonstra itens de lista Markdown incompletos. Rode `python scripts/ste-lint.py examples/linter-edge-cases.md` para confirmar que o linter reporta os dois achados esperados. O arquivo é um fixture de teste e não deve ser usado como prosa STE em conformidade.

Ela **não** reproduz o dicionário oficial de ~900 palavras aprovadas da ASD. O padrão é gratuito para obter, mas não é livre para redistribuir: a Issue 9 permite a reprodução somente com autorização escrita da ASD, ou por oito categorias listadas de organizações às quais este projeto não pertence. Esta skill aplica o *princípio* subjacente (a palavra mais simples disponível, usada sempre do mesmo jeito), em vez de verificar contra uma lista fixa de palavras. Para o português, não há dicionário oficial nem certificação. Para documentação com certificação STE, use o padrão real.

Resumo completo das regras, citações e adaptação para o português: [`references/writing-rules.md`](references/writing-rules.md).

## Instalação

### Instalação rápida (npx skills)

A forma mais rápida de instalar esta skill é pelo [skills CLI](https://skills.sh/) — sem clonar, sem configurar caminhos. Rode-o a partir da raiz do seu projeto:

```bash
npx skills add MateusRosolem/habilidade-asd-ste100
```

Isso baixa a skill do repositório no GitHub e a instala para o projeto atual. A CLI envia telemetria anônima de instalação (nome da skill e data/hora, sem informações pessoais ou do dispositivo) para ajudar a ranquear skills no leaderboard do skills.sh. Defina `DISABLE_TELEMETRY=1` para desativar.

Atualize depois com `npx skills update`.

### Clone

```bash
git clone https://github.com/MateusRosolem/habilidade-asd-ste100 ~/.claude/skills/asd-ste100
```

Isso clona o repositório em `~/.claude/skills/`, tornando a skill disponível em todos os projetos do Claude Code. É a melhor opção para contribuidores e para quem quer um checkout ativo que se atualiza com `git pull`.

## Uso

Acione a skill com um pedido para simplificar ou esclarecer um texto em português:

```
Desambigue esta descrição de ferramenta
Reescreva esta mensagem de erro para que um agente não a interprete mal
Aplique o ASD-STE100 a esta instrução
```

Ou cole o texto e peça ao Claude para "desambigue isto" / "aplique STE100 a isto" / "reduza a ambiguidade deste texto".

Você recebe o texto reescrito de volta e nada além disso. Para ver quais regras foram aplicadas, acrescente "mostre o diff" ou "explique as mudanças" ao pedido.

## Escopo

Feita para: mensagens entre agentes, descrições de ferramentas e funções, mensagens de erro, system prompts, instruções entre agentes — qualquer texto em português que uma máquina ou um leitor não nativo precise interpretar sem um humano para perguntar.

Não feita para: escrita criativa, copy de marketing ou qualquer texto em que voz e nuance são o ponto — o STE é deliberadamente plano e literal por design.

Um limite que vale declarar desde o início: isto corrige a forma de um texto, não a sua substância. Um parágrafo sem nada a dizer sai curto, limpo e ainda vazio.

## Outros idiomas

Esta bifurcação aplica a skill ao português (pt-BR). Para outros idiomas, há adaptações independentes:

- **Inglês (original):** [danyuchn/asd-ste100-skill](https://github.com/danyuchn/asd-ste100-skill) é a skill original, para textos em inglês.
- **Hebraico:** [g4lb/asd-ste100-hebrew-skill](https://github.com/g4lb/asd-ste100-hebrew-skill) é uma adaptação desta skill para hebraico. Inclui um linter para hebraico. A ASD-STE100 define apenas o inglês, então as regras para hebraico são uma adaptação, não um padrão oficial.
- **Indonésio:** [jshsinaga/asd-ste100-indonesian-skill](https://github.com/jshsinaga/asd-ste100-indonesian-skill) adapta esta skill para textos técnicos em indonésio. Suas regras para indonésio são uma adaptação, não um padrão oficial ASD-STE100.
- **Russo:** [erwinete/asd-ste100-ru](https://github.com/erwinete/asd-ste100-ru) adapta esta skill para textos técnicos em russo. Inclui um linter para russo. A ASD-STE100 define apenas o inglês, então as regras para russo são uma adaptação, não um padrão oficial.

## Ferramentas relacionadas

- [meiluosi/rewrite-fidelity-skill](https://github.com/meiluosi/rewrite-fidelity-skill) compara o texto original com a reescrita. Ele sinaliza mudanças de significado e de modalidade. Como usa correspondência de padrões, confira cada sinalização por conta própria.

## Fontes

- [Site oficial da ASD-STE100](https://www.asd-ste100.org/)
- [ASD-STE100 — Sobre o STE](https://www.asd-ste100.org/about_STE.html)
- [ASD Europe — Simplified Technical English](https://www.asd-europe.org/standards-specifications/simplified-technical-english/)
- [Simplified Technical English — Wikipédia](https://en.wikipedia.org/wiki/Simplified_Technical_English)
- [TechScribe — ASD-STE100 Simplified Technical English](https://www.techscribe.co.uk/techw/asd-simplified-technical-english.htm)

## Licença

MIT — veja [LICENSE](LICENSE).
