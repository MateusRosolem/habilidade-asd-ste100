#!/usr/bin/env python3
"""Linter determinístico das regras estruturais do STE descritas em SKILL.md.

Analisa texto em português (pt-BR): as regras lexicais procuram padrões do português, como
locuções com verbo-suporte, gerundismo e tempos compostos com o auxiliar "ter" ou "haver"
flexionado. Verifica apenas regras que podem ser checadas sem o dicionário da ASD. Propositalmente
nunca sinaliza ressalvas ou modalidade (pode, poderia, deve, talvez): a skill trata o grau de certeza
como conteúdo, e um linter que pressionasse as ressalvas para fora reescreveria afirmações.

Uso:
    ste-lint.py FILE [FILE ...]
    echo "text" | ste-lint.py [--json]
    ste-lint.py --baseline 5 FILE      # passa, a menos que as violações rígidas excedam 5
    ste-lint.py --disable passive-voice,present-perfect FILE
    ste-lint.py --selftest

Sai com código 1 quando as violações rígidas ("advisory-free") excedem a linha de base (padrão 0).
Achados consultivos (voz passiva, tempos compostos) nunca fazem a execução falhar.
Sai com código 2 em caso de erro de uso (opção desconhecida, valor inválido, regra desconhecida, arquivo ilegível).
"""
import argparse
import bisect
import contextlib
import functools
import html.entities
import io
import json
import os
import re
import sys
import tempfile
import unicodedata

# ponytail: heurísticas com regex, não um parser. Sem regra de cluster de substantivos — exigiria POS
# tagging para evitar falsos positivos constantes; adicione uma regra baseada em spaCy se um dia for preciso.
# Sem regra de elipse, por escolha do dono: textos técnicos às vezes precisam dela.
# Particípios irregulares do tempo composto: sempre no masculino singular, a forma que o tempo
# composto usa ("tem feito", "temos recebido").
IRREGULAR_PARTICIPLES = "feito|dito|escrito|visto|posto|aberto|coberto|aceito|entregue|pago|gasto|ganho|salvo|sido"
# Particípio regular: -ado/-ido, e os -ído com acento (construído, incluída). O radical não aceita
# vogal acentuada, então adjetivos como "válido", "rápido", "sólido" e "tímido" ficam de fora.
REGULAR_PARTICIPLE = r"(?:[a-zç]+(?:ad|id)|[a-zç]*[aeiou]íd)"
# Particípios irregulares da voz passiva, com flexão de gênero e número.
PASSIVE_PARTICIPLES = (r"(?:(?:feit|dit|escrit|vist|post|abert|cobert|descobert|aceit|eleit|impress"
                       r"|suspens|extint|solt)[oa]s?|entregues?|pag[oa]s?|gast[oa]s?|ganh[oa]s?"
                       r"|salv[oa]s?|pres[oa]s?)")
# Verbos de apoio das locuções que o linter procura (dar início, fazer uso, levar a cabo).
DAR = "dar|dá|dão|dou|damos|deu|deram|dava|davam|dando|dado|dê|deem|dará|darão"
FAZER = "fazer|faz|fazem|faço|fazemos|fez|fizeram|fazia|faziam|fazendo|feito|faça|façam|fará|farão"
LEVAR = "levar|leva|levam|levo|levamos|levou|levaram|levando|levado|leve|levem|levará|levarão"
# Até duas palavras podem ficar entre o modal e o verbo ("deve ainda ter", "pode também ter").
# Um modal logo antes do auxiliar, mesmo em outra linha da frase, protege o achado.
MODAL_PERFECT_PREFIX = re.compile(
    r"\b(?:pode|podem|posso|podemos|poderia|poderiam|deve|devem|devemos|deveria|deveriam"
    r"|precisa|precisam)(?:\s+(?:não|já|também|ainda|talvez|\w+mente)){0,2}\s+$",
    re.I,
)

RULES = [
    ("semicolon", "advisory-free",
     re.compile(r";"),
     "O STE proíbe o ponto e vírgula (regra 8.1). Divida em frases separadas."),
    ("phrasal-verb", "advisory-free",
     re.compile(r"\b(?:(?:" + DAR + r")\s+(?:in[íi]cio|continuidade|seguimento|andamento"
                r"|prosseguimento|uma\s+olhada)"
                r"|(?:" + FAZER + r")\s+uso\s+d(?:e|o|a|os|as)"
                r"|(?:" + LEVAR + r")\s+a\s+cabo)\b", re.I),
     "Locução com verbo-suporte. Use o verbo simples (iniciar, continuar, usar, executar, examinar)."),
    ("marketing-adjective", "advisory-free",
     re.compile(r"\b(?:robust[oa]s?|poderos[oa]s?|inovador(?:a|es|as)?|revolucion[áa]ri[oa]s?"
                r"|disrupt[íi]v[oa]s?|incr[íi]ve(?:l|is)|ultrarr[áa]pid[oa]s?|de\s+ponta"
                r"|de\s+[úu]ltima\s+gera[çc][ãa]o|de\s+classe\s+mundial|sem\s+esfor[çc]o"
                r"|sem\s+complica[çc](?:[ãa]o|[õo]es)"
                r"|seamless|cutting-edge|game-changer|state-of-the-art)\b", re.I),
     "Adjetivo de marketing. Apague-o ou substitua-o pela medida que comprova a afirmação."),
    ("nominalization", "advisory-free",
     re.compile(r"\b(?:(?:realiz|efetu)(?:ar|a|am|o|amos|ou|aram|ando|ado|e|em|ar[áa]|ar[ãa]o)"
                r"\s+(?:(?:a|as|o|os|uma|um)\s+)?\w*(?:ção|ções|são|sões|mento|mentos|agem|agens|ise|ises)\b"
                r"|(?:" + FAZER + r")\s+(?:a|as|uma)\s+\w*(?:ção|ções|são|sões|agem|ise)\b"
                r"|proced(?:er|e|em|eu|eram|endo|a|am|emos|erá|erão)\s+(?:à|às|ao|aos)\s+"
                r"\w*(?:ção|são|mento|agem|ise)\b)", re.I),
     "Ação congelada em substantivo. Use o verbo (analise, e não realize uma análise de)."),
    ("passive-voice", "advisory",
     re.compile(r"\b(?:é|são|foi|foram|era|eram|será|serão|seria|seriam|sido|sendo|fosse|fossem|for|forem)"
                # Palavras em -ado/-ido que não são particípio: "não é nada", "são dados de teste".
                r"\s+(?!(?:nada|cada|vida|ida|lados?|dados?|resultados?|mercados?|teclados?"
                r"|significados?|sentidos?)\b)"
                r"(?:" + REGULAR_PARTICIPLE + r"[oa]s?|" + PASSIVE_PARTICIPLES + r")\b"
                r"(?!\s+(?:para|por)\s+\w+(?:ar|er|ir|ndo)\b)", re.I),
     "Possível voz passiva. Nomeie o agente e use a voz ativa, a menos que o agente seja desconhecido ou irrelevante."),
    ("present-perfect", "advisory",
     # Tempo composto: auxiliar flexionado + particípio masculino singular (invariável). O infinitivo
     # "ter" não entra, então "pode ter falhado" é ressalva protegida. Substantivos comuns ficam de fora.
     re.compile(r"\b(?:tem|têm|tenho|temos|tens|tinha|tinham|tínhamos|tinhas|havia|haviam|havíamos)\s+"
                r"(?:sido\s+)?(?!(?:dado|resultado|pedido|chamado|cuidado|sentido|lado|mercado"
                r"|teclado|significado|estado)\b)"
                r"(?:" + REGULAR_PARTICIPLE + r"o|" + IRREGULAR_PARTICIPLES + r")\b", re.I),
     "Tempo composto. Use o pretérito perfeito simples ou o presente (recebemos, e não temos recebido), a menos que a ação contínua ou repetida seja o ponto (nesse caso, mantenha e sinalize)."),
    ("gerundismo", "advisory-free",
     re.compile(r"\b(?:vou|vai|vamos|vão|irei|irá|iremos|irão)\s+estar\s+\w+ndo\b", re.I),
     "Gerundismo. Use o futuro simples ou o presente (enviaremos, enviamos)."),
]

# Uma palavra, um sentido: grupos de verbos que costumam ser alternados para a mesma ação.
# Apenas pares cujos membros são realmente intercambiáveis: erro, falha e defeito são conceitos
# distintos e ficam de fora.
SYNONYM_GROUPS = [
    ("verificar", "conferir", "checar", "validar"),
    ("excluir", "apagar", "remover", "deletar"),
    ("iniciar", "inicializar", "começar"),
    ("parar", "interromper", "encerrar"),
    ("mostrar", "exibir"),
    ("usar", "utilizar", "empregar"),
    ("corrigir", "consertar", "reparar"),
    ("enviar", "mandar", "transmitir"),
    ("obter", "recuperar", "buscar"),
    ("alterar", "mudar", "modificar"),
]

MAX_WORDS = 25  # limite para descrições; o limite para instruções é 20, mas não dá para detectar sem contexto

CODE_FENCE = re.compile(r"^(`{3,}|~{3,})")
INLINE_CODE = re.compile(r"`[^`]*`")
# Um nome de arquivo solto é código, não um verbo: "verificar-geometria.py" não nomeia ação.
# O lookbehind só inicia uma correspondência no início de um token.
FILE_NAME = re.compile(
    r"(?<![\w./\\:-])[\w./\\:-]*[\w-]\.(?i:py|md|ps1|sh|json|ya?ml|txt|html?|js|css|R|qmd|docx|pptx|xlsx|pdf|png|svg|csv)\b"
)
BACKTICK_RUN = re.compile(r"`+")
# Início de item de lista com qualquer recuo, para encontrar o recuo de conteúdo do item.
LIST_ITEM_INDENT = re.compile(r"^( *)([-*+]|[0-9]{1,9}[.)])( +|$)")
# Marcação que não é prosa: referências de caractere (&nbsp; &#39; &#x2192;) e
# autolinks (<https://...>). Destinos de link inline ("](url") são encontrados por
# _link_destination_end. Uma referência só é marcação quando o GitHub a lê como tal.
CHAR_REF = re.compile(r"&(?:([A-Za-z][A-Za-z0-9]{1,31})|#([0-9]{1,7})|#[xX]([0-9A-Fa-f]{1,6}));")
LINK_OPEN = re.compile(r"\]\(")
BRACKET = re.compile(r"[\[\]]")
# Item de lista ou cerca que pode interromper um parágrafo: marcador de lista ou "1." com texto.
PARAGRAPH_INTERRUPT = re.compile(r" {0,3}(?:[-+*][ \t]+\S|1[.)][ \t]+\S|`{3,}|~{3,})")
AUTOLINK = re.compile(r"<[A-Za-z][A-Za-z0-9+.-]{1,31}:[^<>\s]*>")
EMAIL_AUTOLINK = re.compile(r"<[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
                            r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*>")
# Um autolink estendido do GFM (www.example.com, https://example.com) termina antes de
# espaço em branco ou "<".
GFM_LINK_STOP = re.compile(r"[ \t\r\n<]")
# Uma tag HTML inline de abertura ou fechamento em uma linha (CommonMark 6.6).
INLINE_TAG = re.compile(
    r"<(?:(?P<name>[A-Za-z][A-Za-z0-9-]*)(?:[ \t]+[A-Za-z_:][A-Za-z0-9_.:-]*"
    r"(?:[ \t]*=[ \t]*(?:[^\s\"'=<>`]+|'[^']*'|\"[^\"]*\"))?)*[ \t]*/?"
    r"|/[A-Za-z][A-Za-z0-9-]*[ \t]*)>"
)
# Outro HTML inline (CommonMark 6.6): um comentário, uma instrução de processamento, uma
# declaração, uma seção CDATA. Cada par é (abridor, fechador).
INLINE_HTML_OTHER = ((re.compile(r"<!--"), "-->"), (re.compile(r"<\?"), "?>"),
                     (re.compile(r"<![A-Za-z]"), ">"), (re.compile(r"<!\[CDATA\["), "]]>"))
# O início de uma tag de abertura que continua após o fim da linha: o GitHub permite
# que o espaço em branco entre as partes de uma tag contenha uma quebra de linha. Uma tag de fechamento
# não contém "*" ou "_", então onde ela termina não muda a ênfase.
WRAPPED_TAG = re.compile(
    r"<[A-Za-z][A-Za-z0-9-]*(?:[ \t]+[A-Za-z_:][A-Za-z0-9_.:-]*"
    r"(?:[ \t]*=[ \t]*(?:[^\s\"'=<>`]+|'[^']*'|\"[^\"]*\"))?)*"
    r"(?:[ \t]+(?:[A-Za-z_:][A-Za-z0-9_.:-]*[ \t]*(?:=[ \t]*(?:[^\s\"'=<>`]+|'[^']*|\"[^\"]*)?)?)?)?$"
)
HTML_ITEM_START = re.compile(r"<[A-Za-z!?]")
# O GitHub mostra essas tags como texto (GFM 6.11, a extensão tagfilter).
FILTERED_TAGS = {"title", "textarea", "style", "xmp", "iframe", "noembed", "noframes", "script", "plaintext"}
ATTRIBUTE_VALUE = re.compile(r"=[ \t]*(?:\"[^\"]*\"|'[^']*'|[^\s\"'=<>`]+)")
# CommonMark 6.3 permite que uma implementação limite o aninhamento de parênteses em um
# destino de link. O limite mantém a varredura de uma linha longa linear.
MAX_LINK_PARENS = 32
ASCII_PUNCTUATION = "!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~"
# O espaço em branco ao lado de uma sequência de ênfase, como o parser do GitHub (cmark-gfm) o lê.
UNICODE_SPACE = frozenset("\t\n\f\r \xa0           "
                          "   　")
LIST_ITEM_START = re.compile(
    r"^(?P<indent> {0,3})(?P<marker>[-*+]|[0-9]+[.)])(?P<gap> +)(?P<body>.*)$"
)
CONJUNCTION_END = re.compile(r"\b(?:e|ou)\s*$", re.I)
TABLE_SEPARATOR_CELL = re.compile(r"^:?-+:?$")
# Cabeçalhos, quebras temáticas, delimitadores de front matter e linhas HTML ficam isolados.
STANDALONE_LINE = re.compile(r"^ {0,3}(?:#|<|(?:[-*_=] *){3,}$)")
BLOCKQUOTE_PREFIX = re.compile(r"^ {0,3}(?:> ?)+")
# Um marcador de alerta do GitHub, sozinho na primeira linha de uma citação: "> [!NOTE]".
GITHUB_ALERT = re.compile(r"\[!(?:note|tip|important|warning|caution)\]", re.I)
# Linhas de título de admonition do MkDocs. Quatro espaços permitem um título dentro de um item de lista.
# Somente admonitions ??? suportam o marcador "+" de recolhimento.
ADMONITION_TITLE = re.compile(
    r'^ {0,4}(?:!!!|\?\?\?\+?)[ \t]*[\w-]+'
    r'(?:[ \t]+[\w-]+)*(?:[ \t]+".*")?[ \t]*$'
)
# Rastreia contêineres de bloco comuns, não tags inline ou vazias como span ou hr.
HTML_BLOCK_TAG = re.compile(
    r"<(/?)(address|article|aside|blockquote|body|caption|center|dd|details|"
    r"dialog|dir|div|dl|dt|fieldset|figcaption|figure|footer|form|h[1-6]|"
    r"header|hgroup|html|iframe|legend|li|main|menu|nav|noframes|ol|"
    r"optgroup|option|p|pre|script|search|section|style|summary|table|"
    r"tbody|td|textarea|tfoot|th|thead|title|tr|ul)(?=[\s/>])[^>]*>", re.I,
)
# O recuo e os marcadores de lista antes do texto de uma linha, após seu prefixo de citação.
ITEM_PREFIX = re.compile(r"[ \t]*(?:(?:[-*+]|[0-9]{1,9}[.)])[ \t]+)*")
# Qualquer marcador de lista, em qualquer profundidade, inicia um novo bloco de prosa.
ANY_LIST_ITEM = re.compile(r"^\s*(?:[-*+]|[0-9]+[.)])(?:\s|$)")
# Uma letra ou um dígito: um token sem nenhum dos dois é pontuação, não uma palavra.
WORD_CHAR = re.compile(r"[^\W_]")
# Um token que termina em pontuação final, opcionalmente seguida de
# aspas, colchetes ou marcadores de ênfase Markdown ("**Lead.**").
SENTENCE_END = re.compile(r"[.!?][\"'”’)\]*_]*$")
# Uma sequência de marcadores de ênfase (CommonMark 6.2). Um "*" ou "_" depois da parada encerra
# uma frase somente quando a ênfase o usa: "**Lead.**" usa, "file.*" não usa.
DELIMITER_RUN = re.compile(r"\*+|_+")
# As sequências que _emphasis_runs lê: sequências de ênfase e as sequências de tachado
# do GFM. O parser do GitHub lê no máximo 100 "~" como uma única sequência.
EMPHASIS_RUN = re.compile(r"\*+|_+|~{1,100}")
OPENERS = "\"'“‘([*_"
# Abreviações cujo ponto nunca encerra uma frase.
ABBREVIATIONS = {"sr.", "sra.", "srta.", "dr.", "dra.", "prof.", "profa.", "ex.", "pág.", "págs.", "aprox.", "obs.", "art.", "cap.", "fig.", "vol.", "nº.", "vs.", "cf."}
# Siglas com pontos, como "E.U.A." e "a.C.", encerram uma frase somente quando a
# palavra seguinte começa com letra maiúscula.
DOTTED_ABBREVIATION = re.compile(r"(?:[a-z]\.){2,}", re.I)


# Vogais aceitam a forma acentuada: "ará" casa com "ara", "excluído" com "excluido".
_VOWEL_VARIANTS = {"a": "aáàâã", "e": "eéê", "i": "iíî", "o": "oóôõ", "u": "uúû"}
# Sufixos das conjugações regulares (-ar, -er, -ir), sem acento.
_SUFFIXES = {
    "ar": ("ar", "a", "as", "am", "o", "amos", "ou", "aram", "ando", "ado", "ada", "ados", "adas",
           "ei", "e", "es", "em", "emos", "arei", "aremos", "ara", "arao", "aria", "ariam", "ava", "avam"),
    "er": ("er", "e", "es", "em", "o", "emos", "eu", "eram", "endo", "ido", "ida", "idos", "idas",
           "a", "as", "am", "amos", "erei", "eremos", "era", "erao", "eria", "eriam", "ia", "iam"),
    "ir": ("ir", "e", "es", "em", "o", "imos", "iu", "iram", "indo", "ido", "ida", "idos", "idas",
           "a", "as", "am", "amos", "irei", "iremos", "ira", "irao", "iria", "iriam", "ia", "iam"),
}
# Nos verbos em -ar, estes sufixos do presente do subjuntivo usam o radical de _subjunctive_stem.
_SUBJUNCTIVE = ("e", "es", "em", "emos")
# Formas que a conjugação regular não gera porque o radical muda, somadas às geradas.
_EXTRA_FORMS = {
    "conferir": "confir(?:o|a|as|am)",
    "corrigir": "corrij(?:o|a|as|am)",
    "excluir": "exclu[ií]",
}
# Verbos irregulares: a lista completa das formas.
_IRREGULAR_FORMS = {
    "obter": ("obt[eéê]m|obtenho|obtemos|obteve|obtiveram|obtendo|obtido|obtida|obtidos|obtidas"
              "|obtenha|obtenham|obter[áa]|obter"),
}
# Forma que tem a mesma grafia de outra palavra: "para" (preposição) não conta como "parar".
_EXCLUDED_FORMS = {"parar": "para"}


def _tolerant(suffix):
    """Sufixo como regex em que cada vogal aceita a forma acentuada."""
    return "".join(f"[{_VOWEL_VARIANTS[c]}]" if c in _VOWEL_VARIANTS else c for c in suffix)


def _subjunctive_stem(stem):
    """Radical do subjuntivo de um verbo em -ar: verifiqu-e, comec-e, pagu-e."""
    if stem.endswith("c"):
        return stem[:-1] + "qu"
    if stem.endswith("ç"):
        return stem[:-1] + "c"
    if stem.endswith("g"):
        return stem + "u"
    return stem


@functools.lru_cache(maxsize=None)
def _word_re(base):
    """Regex das formas flexionadas do infinitivo BASE, sem distinguir maiúsculas.

    Monta o radical e os sufixos da conjugação regular do português, com as exceções de
    radical (verificar -> verifique, começar -> comece) e de forma (conferir -> confira, obter).
    """
    if base in _IRREGULAR_FORMS:
        alternatives = [_IRREGULAR_FORMS[base]]
    else:
        stem, ending = base[:-2], base[-2:]
        alternatives = []
        for suffix in _SUFFIXES[ending]:
            root = _subjunctive_stem(stem) if ending == "ar" and suffix in _SUBJUNCTIVE else stem
            alternatives.append(re.escape(root) + _tolerant(suffix))
        if base in _EXTRA_FORMS:
            alternatives.append(_EXTRA_FORMS[base])
    excluded = _EXCLUDED_FORMS.get(base)
    guard = f"(?!{excluded}\\b)" if excluded else ""
    return re.compile(r"\b" + guard + "(?:" + "|".join(alternatives) + r")\b", re.I)


def _count_words(text):
    """Conta os tokens separados por espaços em branco que contêm uma letra ou um dígito.

    Pontuação solta não é palavra: uma vírgula deixada por um trecho de código mascarado,
    ou um travessão com espaços, não torna uma frase mais longa.
    """
    return sum(1 for token in text.split() if WORD_CHAR.search(token))


def _mask_inline_code(text):
    """Apaga trechos de código com espaços do mesmo comprimento, para que as colunas continuem corretas."""
    return INLINE_CODE.sub(lambda match: " " * len(match.group(0)), text)


def _list_item(rest, list_indent, in_paragraph):
    """Retorna a correspondência do item de lista que começa em REST, ou None (CommonMark 5.2).

    REST é uma linha após seu prefixo de citação. Uma quebra temática como "* * *" não é
    um item. IN_PARAGRAPH: a linha, de outro modo, continuaria um parágrafo na mesma
    citação. Nesse caso, um item à esquerda de LIST_INDENT é o próximo item da lista
    aberta, e uma nova lista só começa com um marcador ou "1" seguido de algum texto, e não
    como código indentado.
    """
    if NO_PARAGRAPH.match(rest):
        return None
    item = LIST_ITEM_INDENT.match(rest)
    if not item or not in_paragraph or len(item.group(1)) < list_indent:
        return item
    marker = item.group(2)
    if (len(item.group(1)) < list_indent + 4 and rest[item.end():].strip()
            and (marker in "-*+" or int(marker[:-1]) == 1)):
        return item
    return None


def _breaks_paragraph(depth, line, list_indent):
    """Verdadeiro quando LINE encerra um parágrafo no nível de citação DEPTH, como o laço principal o encerra.

    Estas linhas o encerram (CommonMark 4-5): uma linha em branco ou só de citação, uma citação
    mais profunda, um cabeçalho, uma quebra temática, um sublinhado setext no item aberto, uma cerca que
    não é código indentado, um bloco HTML dos tipos 1 a 6, e um item de lista que pode
    interromper um parágrafo. Uma linha de texto com menos ">" é uma linha preguiçosa e continua
    o parágrafo, mas qualquer item de lista ali o encerra. Um trecho de código também o encerra ali.
    """
    line_depth, rest = _strip_quotes(line.expandtabs(4))
    in_item = _indent_width(rest) >= list_indent
    return (not rest.strip() or line_depth > depth
            or bool(NO_PARAGRAPH.match(rest)
                    or (_fence_step(None, line)[0] and _indent_width(rest) < list_indent + 4)
                    or (line_depth == depth and in_item and SETEXT_UNDERLINE.match(rest))
                    or any(start.match(rest) for start, _ in HTML_BLOCK_KINDS)
                    or _list_item(rest, list_indent, line_depth == depth)))


def _paragraph_runs(lines, start, depth, list_indent, table_lines=()):
    """Retorna (end, last) para o parágrafo que continua em LINES[START].

    END é o índice da linha que o encerra. LAST mapeia cada comprimento de sequência de crases
    para o índice de sua última linha antes de END. Uma única varredura atende a todas as sequências do
    parágrafo, então o custo permanece linear no número de linhas. Uma crase em uma
    linha de tabela é texto, então não fecha nenhum trecho de código. TABLE_LINES guarda os índices
    dessas linhas. LAST responde qual sequência fecha um trecho que já está aberto, e duas coisas não se aplicam
    aqui (CommonMark 6.1): uma barra invertida em um trecho de código é
    texto, então uma sequência escapada ainda fecha o trecho; e o "<" de um
    autolink posterior está no trecho aberto, então uma crase ali também fecha o trecho.
    """
    last, end = {}, start
    while end < len(lines) and not _breaks_paragraph(depth, lines[end], list_indent):
        line = lines[end]
        if end not in table_lines:
            for run in BACKTICK_RUN.finditer(line):
                last[len(run.group())] = end
        end += 1
    return end, last


def _mask_code_spans(line, open_run, closes_later, lines=(), next_index=0, depth=0, skip=0, carry=None,
                     brackets=None, hidden=None):
    """Apaga os trechos de código em LINE, inclusive um trecho que quebra entre linhas.

    OPEN_RUN é o comprimento da sequência de crases de um trecho ainda aberto em uma linha anterior,
    ou 0. LINES[NEXT_INDEX:] são as linhas após LINE. Como no CommonMark 6.1, um
    trecho termina na próxima sequência do mesmo comprimento, e uma sequência que nenhuma sequência
    posterior do parágrafo fecha é texto literal. Fora dos trechos de código, preenche os destinos
    de link inline com sublinhados, apaga os títulos de link e preenche o
    HTML inline que o GitHub não mostra. Vence o que começa primeiro: um trecho de código que
    abre antes de "](" oculta o link, e uma crase em um link, em um
    autolink ou em HTML inline é texto.
    DEPTH é o nível de citação do parágrafo em que LINE está, ou None quando nenhum parágrafo continua após LINE,
    então um link precisa fechar nele. SKIP é onde um link de uma linha anterior
    termina em LINE. Quando um link continua em uma linha posterior, CARRY recebe
    [linhas à frente, coluna após seu ")"]. BRACKETS carrega as marcas "[" abertas de linha em
    linha de um parágrafo. HIDDEN, quando é uma lista, recebe o (início, fim) de cada
    preenchimento de sublinhado e de cada item de autolink e de HTML inline, tudo isso: o GitHub não lê
    sequência de ênfase em nenhum deles, nem onde mostra uma parte (um nome de tag, um nome de atributo).
    Retorna (linha mascarada, sequência aberta).
    """
    masked = list(line)
    start = 0 if open_run else None
    runs = list(BACKTICK_RUN.finditer(line))
    last = {len(run.group()): i for i, run in enumerate(runs)}  # última sequência de cada tamanho
    opens = [m.end() for m in LINK_OPEN.finditer(line) if not _escaped(line, m.start())]
    # Autolinks e tags HTML inline: um trecho de código ou um link dentro deles é texto.
    # Um item é (início, fim, as partes dele que o GitHub não mostra).
    atoms = [(m.start(), m.end(), ()) for pattern in (AUTOLINK, EMAIL_AUTOLINK) for m in pattern.finditer(line)]
    for m in INLINE_TAG.finditer(line):
        # O GitHub não mostra valor de atributo. Uma palavra solta permanece, como na
        # restrição "<one of the two>".
        hide = ()
        if m.group("name") and m.group("name").lower() not in FILTERED_TAGS:
            hide = [value.span() for value in ATTRIBUTE_VALUE.finditer(line, m.end("name"), m.end())]
        atoms.append((m.start(), m.end(), hide))
    atoms += _inline_html_other(line)
    atoms.sort(key=lambda atom: atom[:2])
    atoms = [atom for atom in atoms if not _escaped(line, atom[0])]
    marks = [m.start() for m in BRACKET.finditer(line) if not _escaped(line, m.start())]
    if brackets is None:
        brackets = [[], 0]
    # BRACKETS[0] guarda as marcas "[" do parágrafo que nenhum "]" fechou ainda,
    # Verdadeiro para uma imagem "![". Um "[" abaixo de BRACKETS[1] está em um link, então
    # não abre link (CommonMark 6.3); uma imagem "![" ainda pode abrir uma imagem.
    stack = brackets[0]
    a = 0
    b = 0
    k = 0
    done = skip  # o fim do último trecho de código ou link
    _blank_title(masked, line, 0, skip)  # um título de link de uma linha anterior

    def pop_bracket():
        image = stack.pop()
        active = image or len(stack) >= brackets[1]
        brackets[1] = min(brackets[1], len(stack))
        return image, active

    def take_brackets(limit):
        # Lê as marcas "[" e "]" antes de LIMIT, fora de código, links e tags.
        nonlocal b
        while b < len(marks) and marks[b] < limit:
            pos = marks[b]
            b += 1
            if pos < done:
                continue
            if line[pos] == "[":
                stack.append(pos > 0 and line[pos - 1] == "!" and not _escaped(line, pos - 1))
            elif line[pos + 1:pos + 2] != "(" and stack:
                pop_bracket()  # mask_links lê uma marca "]("

    def take_atoms(limit):
        # Deixa que os autolinks e tags que começam antes de LIMIT comecem primeiro.
        nonlocal a, done
        while a < len(atoms) and atoms[a][0] < limit:
            begin, end, hide = atoms[a]
            a += 1
            if begin < done:
                continue
            take_brackets(begin)
            done = end
            if hidden is not None:
                hidden.append((begin, end))
            # Mantém os espaços, para que a contagem de tokens não mude.
            for left, right in hide:
                masked[left:right] = [c if c.isspace() else "_" for c in line[left:right]]

    def mask_links(limit):
        # Preenche os destinos após as marcas "](" antes de LIMIT.
        nonlocal k, done
        while k < len(opens) and opens[k] <= limit:
            pos = opens[k]
            k += 1
            take_atoms(pos - 2)
            take_brackets(pos - 2)
            if pos - 2 < done or not stack:
                continue  # nenhum "[" abre texto de link, então "](" é texto
            image, active = pop_bracket()
            if not active:
                continue
            later = (lines[index] for index in range(next_index, len(lines)))
            link = _link_destination_end(line, pos, later, depth)
            if link is None or (link[0] == pos and line[pos:link[1]].strip() != ")"):
                continue  # sem destino, um "title" é o destino: uma lacuna que isso lê como ausência de link
            if not image:
                brackets[1] = len(stack)  # um link não contém link
            masked[pos:link[0]] = "_" * (link[0] - pos)
            if hidden is not None:
                hidden.append((pos, link[0]))
            _blank_title(masked, line, link[0], link[1])
            done = link[1]
            if carry is not None and link[2]:
                carry[:] = link[2]

    for i, run in enumerate(runs):
        n = len(run.group())
        if start is not None:
            if n == open_run:
                masked[start:run.end()] = " " * (run.end() - start)
                start, open_run = None, 0
                done = run.end()
            continue
        mask_links(run.start())
        take_atoms(run.start())
        if run.start() < done:
            continue  # uma crase em um link, em um autolink ou em uma tag é texto
        first = run.start()
        if _escaped(line, first):
            first, n = first + 1, n - 1  # uma crase escapada é texto
        if n and (last.get(n, -1) > i or closes_later(n)):
            take_brackets(first)
            start, open_run = first, n
    if start is not None:
        masked[start:] = " " * (len(line) - start)
    else:
        mask_links(len(line))
        take_atoms(len(line))
        take_brackets(len(line))  # um "[" que uma linha posterior pode fechar
    return "".join(masked), open_run


def _inline_html_other(line):
    """Retorna (início, fim, partes ocultas) para cada comentário, instrução de processamento, declaração e
    seção CDATA que começa e termina em LINE.

    O GitHub não mostra nenhum comentário ou declaração. Seu sanitizador de HTML lê
    uma instrução de processamento e um CDATA como um comentário que termina no primeiro ">",
    então mostra o texto após esse ">".
    """
    found = []
    for opener, closer in INLINE_HTML_OTHER:
        for m in opener.finditer(line):
            if closer == "-->" and line.startswith(("<!-->", "<!--->"), m.start()):
                end = line.index(">", m.end()) + 1
                found.append((m.start(), end, [(m.start(), end)]))
                continue
            end = line.find(closer, m.end())
            if end < 0:
                break  # nenhum abridor posterior também fecha
            end += len(closer)
            shown = end if closer in ("-->", ">") else line.index(">", m.start()) + 1
            found.append((m.start(), end, [(m.start(), shown)]))
    return found


def _html_item_wraps(source, masked, hidden, start):
    """Verdadeiro quando um item de HTML inline pode começar em SOURCE e terminar em uma linha posterior.

    MASKED é SOURCE mascarado, com o mesmo comprimento. HIDDEN guarda o (início, fim)
    dos itens que terminam em SOURCE. Uma tag de abertura pode continuar após o fim
    da linha, também um comentário, uma instrução de processamento, uma declaração ou uma
    seção CDATA sem seu fechamento em SOURCE. Um "<" em um trecho de código, em um
    intervalo oculto, após uma barra invertida ou antes de START não inicia item.
    """
    items = sorted(hidden)
    item = 0
    last = {closer: source.rfind(closer) for _, closer in INLINE_HTML_OTHER}
    for m in HTML_ITEM_START.finditer(source, start):
        pos = m.start()
        while item < len(items) and items[item][1] <= pos:
            item += 1
        if (item < len(items) and items[item][0] <= pos) or masked[pos] != "<" or _escaped(source, pos):
            continue
        if WRAPPED_TAG.match(source, pos):
            return True
        for opener, closer in INLINE_HTML_OTHER:
            other = opener.match(source, pos)
            if other and last[closer] < other.end():
                return True
    return False


def _escaped(line, pos):
    """Verdadeiro quando um número ímpar de barras invertidas vem logo antes de LINE[POS]."""
    start = pos
    while start and line[start - 1] == "\\":
        start -= 1
    return (pos - start) % 2 == 1


def _blank_title(masked, line, start, end):
    """Apaga com espaços o título de link em MASKED[START:END], mas mantém seu ")".

    O GitHub não mostra título em texto algum, então ele não é prosa. O ")" permanece, para que o
    link continue sendo um único token na contagem de palavras, como quando não tem título.
    """
    if start < end:
        masked[start:end] = " " * (end - start)
        if line[end - 1] == ")":
            masked[end - 1] = ")"


def _char_ref_is_markup(match):
    """Verdadeiro quando a referência de caractere MATCH é renderizada como um único caractere.

    Uma referência nomeada só conta quando seu nome está na lista do HTML5. Uma
    referência que é renderizada como ponto e vírgula é prosa: o GitHub mostra um ponto e vírgula.
    """
    name, decimal, hexadecimal = match.groups()
    if name is not None:
        return name + ";" in html.entities.html5 and name != "semi"
    value = int(decimal) if decimal is not None else int(hexadecimal, 16)
    return value != ord(";")


def _paragraph_lines(later_lines, depth):
    """Produz (texto, coluna, linhas à frente) para as linhas que continuam o parágrafo.

    TEXT é a linha sem seu prefixo de citação, que termina em COLUMN.

    DEPTH é o nível de citação do parágrafo, ou None quando nenhum parágrafo
    continua. Uma linha em branco, uma citação mais profunda e uma linha que inicia um bloco encerram o
    parágrafo (CommonMark 4.1 a 4.6, 5.1 e 5.2). Uma linha com menos ">" é uma
    linha preguiçosa e continua o parágrafo.
    """
    if depth is None:
        return
    for ahead, line in enumerate(later_lines, 1):
        levels, rest = _strip_quotes(line)
        if (levels > depth or not rest.strip() or NO_PARAGRAPH.match(rest)
                or SETEXT_UNDERLINE.match(rest) or PARAGRAPH_INTERRUPT.match(rest)
                or any(start.match(rest) for start, _ in HTML_BLOCK_KINDS)):
            return
        yield rest, len(line) - len(rest), ahead


def _skip_link_gap(item, pos, rest):
    """Pula espaços e tabulações a partir de POS, com no máximo uma quebra de linha.

    ITEM é (texto, coluna, linhas à frente), e REST produz os próximos itens do
    parágrafo. Retorna (item, pos, crossed), ou None quando o parágrafo termina.
    """
    while pos < len(item[0]) and item[0][pos] in " \t":
        pos += 1
    if pos < len(item[0]):
        return item, pos, False
    item = next(rest, None)
    if item is None:
        return None
    pos = 0
    while pos < len(item[0]) and item[0][pos] in " \t":
        pos += 1
    return item, pos, True


def _skip_link_title(item, pos, rest):
    """Retorna (item, pos) após um título de link que começa em POS, ou None.

    ITEM é (texto, coluna, linhas à frente). O título pode continuar nas próximas linhas
    do parágrafo (REST), mas precisa fechar antes que o parágrafo termine.
    """
    line = item[0]
    closer = {'"': '"', "'": "'", "(": ")"}[line[pos]]
    pos += 1
    while True:
        while pos < len(line):
            if line[pos] == "\\" and pos + 1 < len(line) and line[pos + 1] in ASCII_PUNCTUATION:
                pos += 2
                continue
            if line[pos] == closer:
                return item, pos + 1
            if closer == ")" and line[pos] == "(":
                return None
            pos += 1
        item, pos = next(rest, None), 0
        if item is None:
            return None
        line = item[0]


def _link_destination_end(text, start, later_lines=(), depth=None):
    """Retorna (fim do destino, fim do link, carry) para o destino em START, ou None.

    START fica após "](". CommonMark 6.3: o destino fica em <...>, ou não tem
    espaço nem caractere de controle e seus parênteses estão balanceados. Um
    título opcional e ")" devem seguir, no mesmo parágrafo. LATER_LINES são
    as linhas após TEXT, e DEPTH é o nível de citação do parágrafo (veja
    _paragraph_lines). Cada intervalo de espaços e tabulações pode conter uma quebra de linha,
    e o título pode se estender por várias linhas. O fim do link fica após ")" quando o link
    fecha em TEXT; caso contrário, fica no fim de TEXT, e CARRY é então (linhas à frente,
    coluna após ")") da linha em que ele fecha; caso contrário, None.
    """
    pos = start
    if pos < len(text) and text[pos] == "<":
        pos += 1
        while pos < len(text) and text[pos] not in "<>":
            pos += 2 if text[pos] == "\\" and pos + 1 < len(text) else 1
        if pos >= len(text) or text[pos] != ">":
            return None
        end = pos + 1
    else:
        parens = 0
        while pos < len(text):
            char = text[pos]
            if char == "\\" and pos + 1 < len(text) and text[pos + 1] in ASCII_PUNCTUATION:
                pos += 2
                continue
            if char <= " " or char == "\x7f":
                break
            if char == "(":
                parens += 1
                if parens > MAX_LINK_PARENS:
                    return None
            elif char == ")":
                if parens == 0:
                    break
                parens -= 1
            pos += 1
        if parens:
            return None
        end = pos
    rest = _paragraph_lines(later_lines, depth)
    gap = _skip_link_gap((text, 0, 0), end, rest)
    if gap is None:
        return None
    item, pos, crossed = gap
    if (crossed or pos > end) and item[0][pos] in "\"'(":
        title = _skip_link_title(item, pos, rest)
        if title is None:
            return None
        gap = _skip_link_gap(*title, rest)
        if gap is None:
            return None
        item, pos, _ = gap
    if item[0][pos] != ")":
        return None
    if item[2] == 0:
        return end, pos + 1, None
    return end, len(text), (item[2], item[1] + pos + 1)


def _mask_non_prose(text, hidden=None):
    """Preenche referências de caractere e autolinks.

    O preenchimento usa sublinhados, não espaços, para que um token continue sendo um token e as
    contagens de palavras não mudem. Um sublinhado não é caractere de palavra para _count_words.
    Trechos de código e destinos de link são apagados por _mask_code_spans. HIDDEN,
    quando é uma lista, recebe o (início, fim) de cada preenchimento.
    """
    out = []
    pos = done = 0
    while pos < len(text):
        end = None
        if text[pos] == "&":
            ref = CHAR_REF.match(text, pos)
            if ref and _char_ref_is_markup(ref):
                end = ref.end()
        if end is None and text[pos] == "<":
            link = AUTOLINK.match(text, pos) or EMAIL_AUTOLINK.match(text, pos)
            if link:
                end = link.end()
        if end is None:
            pos += 1
            continue
        out.append(text[done:pos])
        out.append("_" * (end - pos))
        if hidden is not None:
            hidden.append((pos, end))
        pos = done = end
    out.append(text[done:])
    return "".join(out)


def _gfm_autolinks(source, masked, start, depth, hidden):
    """Adiciona o (início, fim) de cada autolink em SOURCE[START:] a HIDDEN, para a visão de ênfase.

    São os links que _mask_non_prose deixa: um autolink estendido do GFM
    (www.example.com, https://example.com). Um autolink de e-mail
    (<user@example.com>) já está em HIDDEN, então o caso "<" aqui é apenas
    uma proteção. O GitHub lê um "*" ou "_" em um link como texto. MASKED
    é SOURCE mascarado: um link começa somente onde os dois concordam, e não
    em um intervalo que HIDDEN já contém, então não em código, destino de link,
    autolink ou HTML inline (tudo isso, também o texto de uma instrução de
    processamento após seu primeiro ">"). START é onde o texto da linha
    começa, após uma citação ou marcador de lista. Como no GitHub (cmark-gfm), nenhum
    autolink estendido começa após um "[" que nenhum "]" ainda fechou. DEPTH é o número de
    marcas "[" desse tipo antes da linha. Retorna o número após a linha.
    """
    items = []  # os intervalos em HIDDEN, mesclados
    for begin, end in sorted(hidden):
        if items and begin <= items[-1][1]:
            items[-1][1] = max(items[-1][1], end)
        else:
            items.append([begin, end])
    item = 0
    pos = start
    while pos < len(source):
        while item < len(items) and items[item][1] <= pos:
            item += 1
        if item < len(items) and items[item][0] <= pos:
            pos = items[item][1]
            continue
        char = masked[pos]
        if char != source[pos] or (char in "[]<" and _escaped(source, pos)):
            pos += 1
            continue
        link = None
        if char == "[":
            depth += 1
        elif char == "]":
            depth = max(depth - 1, 0)
        elif char == "<":
            email = EMAIL_AUTOLINK.match(source, pos)
            link = email and email.span()
        elif depth == 0 and char in "w:":
            link = _gfm_extended_autolink(source, pos, start)
        if link:
            hidden.append(link)
            pos = link[1]
        else:
            pos += 1
    return depth


def _fill(text, ranges):
    """Retorna TEXT com cada (início, fim) em RANGES preenchido com sublinhados, no mesmo comprimento."""
    for start, end in ranges:
        text = text[:start] + "_" * (end - start) + text[end:]
    return text


def _gfm_extended_autolink(text, pos, start):
    """Retorna (início, fim) do autolink estendido do GFM em "w" ou ":" em TEXT[POS], ou None.

    Segue www_match e url_match do parser do GitHub (cmark-gfm). Um link
    "www." começa após espaço em branco, "*", "_", "~" ou "(", ou em START. Um
    ":" encerra o esquema http, https ou ftp, que inicia o link. O domínio
    deve passar em _gfm_domain. O link termina antes de espaço em branco ou "<", sem
    sua pontuação final (_gfm_link_end). Um ":" escapado tem uma barra invertida
    antes dele, então não há esquema.
    """
    if text[pos] == "w":
        if pos > start and text[pos - 1] not in "*_~( \t\r\n":
            return None
        if not text.startswith("www.", pos) or not _gfm_domain(text, pos):
            return None
        begin = pos
    else:
        begin = pos
        while begin > start and text[begin - 1].isascii() and text[begin - 1].isalpha():
            begin -= 1
        if (text[begin:pos].lower() not in ("http", "https", "ftp") or not text.startswith("://", pos)
                or pos + 3 >= len(text) or _flanking(text[pos + 3]) != "other"
                or not _gfm_domain(text, pos + 3)):
            return None
    stop = GFM_LINK_STOP.search(text, pos)
    end = _gfm_link_end(text, pos, stop.start() if stop else len(text))
    return (begin, end) if end > pos else None


def _gfm_domain(text, start):
    """Verdadeiro quando o GitHub lê o domínio em TEXT[START:] como o domínio de um link (cmark-gfm check_domain).

    O domínio termina no primeiro caractere que não é letra, dígito,
    "-", "_", "." ou um após uma barra invertida. Um sublinhado em uma de suas duas últimas
    partes torna aquilo não um domínio, a menos que tenha mais de dez pontos. (O cmark-gfm
    também exige um ponto no domínio de um link "www.": o ponto de "www." conta,
    a menos que o parágrafo termine ali, e nesse caso o link não contém "*" ou "_".)
    O cmark-gfm lê o domínio byte a byte, então termina após o primeiro
    caractere que não é ASCII.
    """
    dots = before_last = in_last = 0  # os pontos e os sublinhados nas duas últimas partes
    pos = start + 1 if text[start].isascii() else len(text)
    while pos < len(text):
        char = text[pos]
        if char == "\\" and pos + 1 < len(text):
            pos += 1
            char = text[pos]
        if char == "_":
            in_last += 1
        elif char == ".":
            before_last, in_last = in_last, 0
            dots += 1
        elif not char.isascii() or (char != "-" and _flanking(char) != "other"):
            break
        pos += 1
    return not (before_last or in_last) or dots > 10


def _gfm_link_end(text, start, end):
    """Retorna END sem a pontuação final que o GitHub deixa fora de um link (cmark-gfm autolink_delim).

    TEXT[START:END] é o link a partir de seu "w" ou ":". A pontuação é
    ? ! . , : * _ ~ ' ", uma referência de caractere como "&amp;", e um ")" que
    não tem "(" no link.
    """
    opening, closing = text.count("(", start, end), text.count(")", start, end)
    while end > start:
        char = text[end - 1]
        if char == ")":
            if closing <= opening:
                break
            closing -= 1
        elif char == ";":
            ref = end - 2
            while ref > start and text[ref].isascii() and text[ref].isalpha():
                ref -= 1
            if ref < end - 2 and text[ref] == "&":
                end = ref
                continue
        elif char not in "?!.,:*_~'\"":
            break
        end -= 1
    return end


def _emphasis_view(source, masked, hidden):
    """Retorna SOURCE com cada "*", "_" e "~" que a mascaragem ocultou exibidos como "x".

    MASKED é SOURCE mascarado, com o mesmo comprimento. HIDDEN guarda o (início, fim)
    de cada preenchimento de sublinhado, onde um "_" permanece o mesmo, de cada item de autolink e de
    HTML inline, e de cada autolink que _gfm_autolinks encontra. As
    sequências de ênfase são lidas nesta visão, como o GitHub as lê: um trecho de código
    ao lado de "**" é uma crase ali, e um "*" ou "_" em um trecho de código, em um destino de link,
    em um autolink ou em HTML inline não é sequência.
    """
    view = ["x" if original in "*_~" and char != original else original
            for char, original in zip(masked, source)]
    for start, end in hidden:
        for index in range(start, end):
            if view[index] in "*_~":
                view[index] = "x"
    return "".join(view)


def _flanking(char):
    """Classifica CHAR ao lado de uma sequência delimitadora: "space", "punct" ou "other".

    As classes são as do parser do GitHub (cmark-gfm): pontuação é pontuação ASCII
    ou um caractere Unicode P*, então um símbolo como "→" é "other".
    """
    if char in UNICODE_SPACE:
        return "space"
    if char in ASCII_PUNCTUATION or (char > "\x7f" and unicodedata.category(char)[0] == "P"):
        return "punct"
    return "other"


def _emphasis_runs(text):
    """Retorna os fins dos "*" e "_" em TEXT que a ênfase usa.

    TEXT é um bloco de prosa. Isto segue as regras de sequência delimitadora do
    CommonMark 6.2 e seu procedimento "process emphasis". Uma sequência esquerda-flanqueada
    pode abrir, e uma sequência direita-flanqueada pode fechar. Uma sequência "_" que é as duas
    abre somente após pontuação e fecha somente antes de pontuação, então um sublinhado
    dentro de uma palavra não faz nem uma coisa nem outra. Uma sequência fecha quando uma sequência aberta do mesmo
    caractere vem antes dela em qualquer lugar do bloco, também em uma frase anterior. Aplica-se a regra do 3: quando uma das duas sequências pode tanto abrir
    quanto fechar, seus comprimentos não podem somar um múltiplo de 3, a menos que ambos sejam
    múltiplos de 3. As sequências abertas entre as duas fecham junto com elas, e seus
    marcadores continuam sendo texto. A ênfase usa uma sequência quando usa um ou mais de seus
    marcadores, para abrir ou fechar. Uma barra invertida torna o primeiro marcador de uma sequência
    texto. Como no parser do GitHub (cmark-gfm), as sequências de tachado ("~" e
    "~~") estão na mesma pilha: um fechador remove seu abridor e as
    sequências entre eles. Um "~" ao lado de uma sequência "*" ou "_" é ignorado quando a
    sequência é classificada. BOTTOMS mantém o custo linear: após uma busca por um abridor
    falhar, a próxima busca por um fechador do mesmo caractere e comprimento
    módulo 3 para ali.
    """
    ends = set()
    stack = []  # [caractere, comprimento restante, comprimento, pode fechar, deslocamento final] de cada sequência aberta
    bottoms = {}  # (caractere, comprimento % 3) de um fechador -> tamanho da pilha abaixo do qual nenhum abridor serve

    def cut(size):
        del stack[size:]
        for key in bottoms:
            bottoms[key] = min(bottoms[key], size)

    for run in EMPHASIS_RUN.finditer(text):
        start = run.start() + _escaped(text, run.start())  # uma barra invertida torna o primeiro marcador texto
        if start == run.end():
            continue
        char, length = run.group()[0], run.end() - start
        if char == "~" and length > 2:
            continue  # uma sequência de tachado tem um ou dois marcadores
        left, right = start, run.end()
        while char != "~" and left and text[left - 1] == "~":
            left -= 1
        while char != "~" and right < len(text) and text[right] == "~":
            right += 1
        before = _flanking(text[left - 1]) if left else "space"
        after = _flanking(text[right]) if right < len(text) else "space"
        can_open = after != "space" and (after != "punct" or before != "other")
        can_close = before != "space" and (before != "punct" or after != "other")
        if char == "_":
            can_open, can_close = (can_open and (not can_close or before == "punct"),
                                   can_close and (not can_open or after == "punct"))
        full = length
        while can_close and length:
            key = (char, full % 3)
            for index in range(len(stack) - 1, bottoms.get(key, 0) - 1, -1):
                open_char, open_left, open_full, open_close, open_end = stack[index]
                if open_char == char and not ((open_close or can_open) and (open_full + full) % 3 == 0
                                              and (open_full % 3 or full % 3)):
                    break
            else:
                bottoms[key] = len(stack)
                break
            if char == "~":
                cut(index)  # o tachado fecha, com as duas sequências e todas as sequências entre elas
                length = 0
                break
            ends.update((run.end(), open_end))
            used = 2 if length >= 2 and open_left >= 2 else 1
            length -= used
            if open_left > used:
                stack[index][1] -= used
                cut(index + 1)
            else:
                cut(index)
        if can_open and length:
            stack.append([char, length, full, can_close, run.end()])
    return ends


def _sentence_starts(text, view=None, emphasis=None):
    """Retorna o deslocamento de cada início de frase em text.

    Uma frase termina em uma palavra que termina em pontuação final, após quaisquer
    aspas ou colchetes de fechamento. Abreviações conhecidas não encerram uma frase.
    VIEW é TEXT como _emphasis_view o fornece, onde as sequências de ênfase são lidas.
    Um "*" ou "_" após a parada encerra a frase somente quando a ênfase o usa,
    como o GitHub mostra. Um sublinhado que a mascaragem colocou ali não é sequência.
    EMPHASIS guarda os fins das sequências que a ênfase usa. Quando é
    None, as sequências são lidas em VIEW. Uma passagem pelas palavras mantém o custo
    linear no comprimento do texto.
    """
    words = list(re.finditer(r"\S+", text))
    if not words:
        return [0]
    view = text if view is None else view
    if emphasis is None:
        emphasis = _emphasis_runs(view)
    starts = [words[0].start()]
    for word, next_word in zip(words, words[1:]):
        end = SENTENCE_END.search(word.group())
        if not end:
            continue
        if not all(run.end() in emphasis
                   for run in DELIMITER_RUN.finditer(view, word.start() + end.start(), word.end())):
            continue
        core = word.group()[:end.start() + 1].lstrip(OPENERS)
        if core.lower() in ABBREVIATIONS:
            continue
        if (DOTTED_ABBREVIATION.fullmatch(core)
                and not next_word.group().lstrip(OPENERS)[:1].isupper()):
            continue
        starts.append(next_word.start())
    return starts


def _long_sentence_findings(pieces, filename, emphasis=None):
    """Sinaliza frases longas em um bloco de prosa.

    pieces é uma lista de tuplas (lineno, source_column, text, view, ...). TEXT é a
    linha com trechos de código e links mascarados. VIEW é a linha como _emphasis_view
    a fornece, com o mesmo comprimento. Os textos são unidos com espaços, para que uma
    frase quebrada entre linhas de origem seja contada uma vez, e cada achado
    aponta para a linha e a coluna onde ela começa. EMPHASIS guarda os fins
    das sequências que a ênfase usa nas visões unidas, ou None.
    """
    offsets, position = [], 0
    for piece in pieces:
        offsets.append(position)
        position += len(piece[2]) + 1
    joined = " ".join(piece[2] for piece in pieces)
    view = " ".join(piece[3] for piece in pieces)
    findings = []
    starts = _sentence_starts(joined, view, emphasis)
    for start, end in zip(starts, starts[1:] + [len(joined)]):
        n = _count_words(joined[start:end])
        if n <= MAX_WORDS:
            continue
        index = bisect.bisect_right(offsets, start) - 1
        offset = offsets[index]
        lineno, source_column = pieces[index][:2]
        findings.append({"file": filename, "line": lineno,
                         "col": source_column + start - offset + 1,
                         "rule": "long-sentence", "level": "advisory-free",
                         "match": f"{n} words",
                         "message": f"A frase tem {n} palavras (limite {MAX_WORDS}). Divida-a."})
    return findings


def _wrapped_findings(prose, filename):
    """Retorna os achados de RULES que uma quebra de linha divide: "spin" no fim de uma linha, "up" na seguinte.

    PROSE é um bloco como lint() o coleta. check() lê cada linha isoladamente,
    então não encontra uma correspondência que se estende por duas linhas. Isto une as linhas de
    cada parágrafo do bloco com um espaço e mantém as correspondências que começam e
    terminam em linhas diferentes.
    """
    findings = []
    start = 0
    while start < len(prose):
        end = start + 1
        while end < len(prose) and prose[end][4] == prose[start][4]:
            end += 1
        run, start = prose[start:end], end
        joined, offsets, columns = "", [], []
        for lineno, column, text, *_ in run:
            stripped = text.strip()
            if joined:
                joined += " "
            offsets.append(len(joined))
            columns.append(column + len(text) - len(text.lstrip()))
            joined += stripped
        for rule_id, level, pattern, msg in RULES:
            for m in pattern.finditer(joined):
                first = bisect.bisect_right(offsets, m.start()) - 1
                if first == bisect.bisect_right(offsets, m.end() - 1) - 1:
                    continue
                if rule_id == "present-perfect" and MODAL_PERFECT_PREFIX.search(joined[:m.start()]):
                    continue
                findings.append({"file": filename, "line": run[first][0],
                                 "col": columns[first] + m.start() - offsets[first] + 1,
                                 "rule": rule_id, "level": level,
                                 "match": m.group(0), "message": msg})
    return findings


def _block_emphasis(blocks):
    """Retorna, para cada bloco em BLOCKS, os fins das sequências que a ênfase usa.

    Um bloco é uma lista de partes (lineno, source_column, text, view, paragraph, wraps,
    unsure), e os deslocamentos ficam em suas visões unidas com espaços.
    O GitHub lê a ênfase de um parágrafo como um todo. Uma linha preguiçosa de continuação
    permanece nesse parágrafo e nesse bloco. Um flush (esvaziamento) ainda pode dividir um
    parágrafo, então as sequências são lidas nas visões unidas de todas as partes de um
    PARAGRAPH. WRAPS é True quando um item de HTML inline pode começar na
    parte e terminar em uma linha posterior. A visão não mostra onde esse item
    termina. UNSURE é True quando o GitHub pode colocar a linha em outro parágrafo
    do que o laço principal faz. Assim, quando uma parte que não é a última de um
    parágrafo quebra, ou quando uma parte é incerta, cada sequência desse parágrafo
    conta como usada, como antes desta verificação.
    """
    flat = [piece for block in blocks for piece in block]
    paragraphs = {}  # parágrafo -> os índices de suas partes em FLAT
    for index, piece in enumerate(flat):
        paragraphs.setdefault(piece[4], []).append(index)
    used = [None] * len(flat)  # os fins de sequência de cada parte, na sua visão
    for indexes in paragraphs.values():
        view = " ".join(flat[index][3] for index in indexes)
        if any(flat[index][5] for index in indexes[:-1]) or any(flat[index][6] for index in indexes):
            ends = [run.end() for run in DELIMITER_RUN.finditer(view)]
        else:
            ends = sorted(_emphasis_runs(view))
        offset = 0
        for index in indexes:
            size = len(flat[index][3])
            low = bisect.bisect_right(ends, offset)
            high = bisect.bisect_right(ends, offset + size)
            used[index] = [end - offset for end in ends[low:high]]
            offset += size + 1
    result, index = [], 0
    for block in blocks:
        ends, offset = set(), 0
        for piece in block:
            ends.update(offset + end for end in used[index])
            offset += len(piece[3]) + 1
            index += 1
        result.append(ends)
    return result


# Um nível de citação: até três espaços, ">" e um espaço opcional.
QUOTE_LEVEL = re.compile(r" {0,3}> ?")


def _strip_quotes(line, depth=None):
    """Retorna (levels, rest): os níveis de citação que iniciam LINE e o texto após eles.

    Com DEPTH, remove no máximo DEPTH níveis: um ">" mais profundo é conteúdo.
    """
    levels, pos = 0, 0
    while depth is None or levels < depth:
        level = QUOTE_LEVEL.match(line, pos)
        if not level:
            break
        levels, pos = levels + 1, level.end()
    return levels, line[pos:]


def _indent_width(text):
    """Colunas dos espaços e tabulações que iniciam TEXT, com parada de tabulação de 4."""
    return len(text[:len(text) - len(text.lstrip(" \t"))].expandtabs(4))


def _fence_ends_with_quote(fence, line):
    """Verdadeiro quando LINE tem menos níveis de citação que a cerca aberta FENCE."""
    return fence is not None and _strip_quotes(line.expandtabs(4), fence[1])[0] < fence[1]


# Um marcador de lista seguido de uma cerca, no início de uma linha. No máximo três espaços de
# recuo, também após um prefixo de citação. Um espaço ou uma tabulação segue o marcador.
# Cada espaço do prefixo de citação tem um lugar para ir, então um prefixo profundo não
# faz a regex retroceder (#75).
MARKER_THEN_FENCE = re.compile(
    r"^((?: {0,3}>(?: {0,4}>)* ?)?)( {0,3})([-*+]|[0-9]{1,9}[.)])([ \t]+)(`{3,}|~{3,})"
)


def _line_for_opening_fence(line, in_paragraph=False, list_indent=0):
    """Retorna LINE com um marcador de lista apagado quando uma cerca o segue.

    O marcador mantém sua largura, então o recuo da cerca não se move. Uma linha que
    não tem esse formato é retornada sem alteração. O marcador é apagado somente
    quando um item de lista pode iniciar em LINE: IN_PARAGRAPH (a linha, de outro modo,
    continuaria um parágrafo em seu nível de citação) e LIST_INDENT vão para _list_item.
    Assim, "2. ```" após uma linha de parágrafo é texto, não uma cerca. A
    passagem de conjunção solta não usa isto: ela já rastreia uma cerca em uma
    linha de marcador.
    """
    match = MARKER_THEN_FENCE.match(line)
    if not match:
        return line
    gap = len((line[:match.end(4)].expandtabs(4)))-len(line[:match.start(4)].expandtabs(4))
    if gap > 4:
        # Mais de quatro espaços após o marcador: a cerca é código indentado no item.
        return line
    rest = _strip_quotes(line.expandtabs(4))[1]
    if not _list_item(rest, list_indent, in_paragraph):
        return line
    return line[:match.start(3)] + (" " * len(match.group(3))) + line[match.end(3):]


def _fence_item_indent(fence_line, raw_line, fence, list_indent, list_depth=0):
    """Retorna o recuo de conteúdo do item de lista que contém uma nova FENCE, ou 0.

    FENCE_LINE é RAW_LINE com um marcador de lista apagado quando a cerca está na
    linha desse marcador: então o item é o novo. Caso contrário, a cerca está no
    item aberto quando seu recuo alcança LIST_INDENT e ela está no nível de citação
    desse item, LIST_DEPTH. O recuo conta após o prefixo de citação da
    cerca.
    """
    if fence_line != raw_line:
        item = LIST_ITEM_INDENT.match(_strip_quotes(raw_line.expandtabs(4), fence[1])[1])
        if item:
            spaces = len(item.group(3))
            # Mais de quatro espaços após o marcador: o conteúdo começa uma coluna depois dele.
            return len(item.group(0)) if 0 < spaces <= 4 else len(item.group(0)) - spaces + 1
    return list_indent if list_indent and fence[2] >= list_indent and fence[1] == list_depth else 0


def _fence_step(fence, line):
    """Retorna (is_fence_line, open_fence) após LINE.

    FENCE é None, ou a cerca aberta como (sequência, nível de citação, recuo). Isto segue
    o CommonMark 4.5 para citações e para a própria cerca: uma cerca em um bloco de citação
    termina quando sua citação termina. Somente uma sequência do mesmo caractere, de pelo menos o mesmo comprimento,
    com apenas espaços ou tabulações depois, fecha o bloco. Uma cerca de crase não tem
    crase em sua string de informação. Itens de lista não são rastreados, então o recuo de uma
    cerca não é limitado a três colunas. Uma cerca de fechamento pode ter no máximo três
    colunas a mais de recuo que a cerca de abertura, também no nível superior.
    """
    # Tabulações viram espaços a partir da coluna real, então uma tabulação após ">" é contada corretamente.
    line = line.expandtabs(4)
    if fence is None:
        depth, rest = _strip_quotes(line)
        content = rest.lstrip(" \t")
        marker = CODE_FENCE.match(content)
        if not marker:
            return False, None
        run = marker.group(1)
        if run[0] == "`" and "`" in content[marker.end():]:
            return False, None
        return True, (run, depth, _indent_width(rest))
    if _fence_ends_with_quote(fence, line):
        # A citação que contém a cerca terminou, então a cerca também terminou.
        return _fence_step(None, line)
    run, depth, indent = fence
    rest = _strip_quotes(line, depth)[1]
    content = rest.lstrip(" \t")
    marker = CODE_FENCE.match(content)
    if (marker and marker.group(1)[0] == run[0] and len(marker.group(1)) >= len(run)
            and _indent_width(rest) <= indent + 3
            and not content[marker.end():].strip(" \t")):
        return True, None
    return False, fence


# CommonMark 4.6: como cada tipo de bloco HTML começa e o texto que o encerra.
# None: o bloco termina em uma linha em branco (tipos 6 e 7).
_BLOCK_TAGS = (
    "address|article|aside|base|basefont|blockquote|body|caption|center|col|colgroup|dd|"
    "details|dialog|dir|div|dl|dt|fieldset|figcaption|figure|footer|form|frame|frameset|"
    "h[1-6]|head|header|hr|html|iframe|legend|li|link|main|menu|menuitem|nav|noframes|ol|"
    "optgroup|option|p|param|search|section|summary|table|tbody|td|tfoot|th|thead|title|"
    "tr|track|ul"
)
HTML_BLOCK_KINDS = [
    (re.compile(r"^ {0,3}<(?:script|pre|style|textarea)(?:[ \t]|>|$)", re.I),
     re.compile(r"</(?:script|pre|style|textarea)>", re.I)),
    (re.compile(r"^ {0,3}<!--"), re.compile(r"-->")),
    (re.compile(r"^ {0,3}<\?"), re.compile(r"\?>")),
    (re.compile(r"^ {0,3}<!\[CDATA\["), re.compile(r"\]\]>")),
    (re.compile(r"^ {0,3}<![A-Za-z]"), re.compile(r">")),
    (re.compile(rf"^ {{0,3}}</?(?:{_BLOCK_TAGS})(?:[ \t]|/?>|$)", re.I), None),
]
HTML_COMMENT_END = HTML_BLOCK_KINDS[1][1]
# Tipo 7: uma tag completa de abertura ou fechamento sozinha em sua linha (gramática do CommonMark 6.6).
# Não pode interromper um parágrafo. Em uma linha, o espaço em branco do CommonMark é um espaço ou uma
# tabulação: um espaço sem quebra ou outro espaço Unicode é texto, então a linha não é tag.
_ATTRIBUTE = (r"[ \t]+[A-Za-z_:][A-Za-z0-9_.:-]*"
              r"(?:[ \t]*=[ \t]*(?:[^ \t\"'=<>`]+|'[^']*'|\"[^\"]*\"))?")
# Os nomes do tipo 1 (pre, script, style, textarea) nunca iniciam um bloco do tipo 7,
# nem como tag de abertura nem como tag de fechamento. Um nome personalizado como pre-x não é nome do tipo 1.
_TYPE1_NAME = r"(?!(?i:pre|script|style|textarea)(?![A-Za-z0-9-]))"
HTML_TYPE7 = re.compile(
    rf"^ {{0,3}}(?:<{_TYPE1_NAME}[A-Za-z][A-Za-z0-9-]*(?:{_ATTRIBUTE})*[ \t]*/?>"
    rf"|</{_TYPE1_NAME}[A-Za-z][A-Za-z0-9-]*[ \t]*>)[ \t]*$")
# Linhas que encerram um parágrafo e não são linha de parágrafo, após o prefixo de citação: um cabeçalho ATX
# e uma quebra temática de um caractere repetido. Uma linha de citação sem texto
# também encerra um parágrafo.
NO_PARAGRAPH = re.compile(
    r"^ {0,3}(?:#{1,6}(?:[ \t]|$)|(?:-[ \t]*){3,}$|(?:\*[ \t]*){3,}$|(?:_[ \t]*){3,}$)")
# Um sublinhado setext. Encerra um parágrafo somente quando há um parágrafo aberto no mesmo
# nível de citação. Caso contrário é texto, também como linha preguiçosa após uma citação (CommonMark 4.3).
SETEXT_UNDERLINE = re.compile(r"^ {0,3}(?:=+|-+)[ \t]*$")


def _html_block_step(block, line, in_paragraph):
    """Retorna (in_html_block, open_block) para LINE.

    BLOCK é None, False (um bloco HTML que termina em uma linha em branco), ou o padrão
    que encerra o bloco aberto. IN_PARAGRAPH: um parágrafo está aberto antes de LINE. Um ">"
    em um bloco HTML é texto, então não abre cerca.
    """
    if block is None:
        for start, end in HTML_BLOCK_KINDS:
            if start.match(line):
                block = False if end is None else end
                break
        else:
            if in_paragraph or not HTML_TYPE7.match(line):
                return False, None
            block = False
    if block is False:
        return bool(line.strip()), (block if line.strip() else None)
    return True, (None if block.search(line) else block)


# O GitHub mostra o texto de um bloco HTML do tipo 6 ou 7. Também mostra o texto de um
# bloco <script>, <style> ou <textarea>, porque escapa essas tags (tagfilter). Ele
# mostra um bloco <pre> como código, e oculta um comentário e um bloco "<?", "<!X" ou CDATA.
SHOWN_TYPE1 = re.compile(r"^ {0,3}<(?i:script|style|textarea)(?:[ \t]|>|$)")


def _block_shows_text(block, line):
    """Verdadeiro quando o GitHub mostra o texto do BLOCO HTML que começa em LINE como prosa."""
    return block is False or bool(SHOWN_TYPE1.match(line))


def _tab_item(line):
    """Casa LINE como um marcador de lista que o parser lê como nenhum item, ou retorna None.

    O marcador tem uma tabulação depois, ou nada depois (um item vazio). As tabulações viram
    espaços, então a correspondência tem as colunas do GitHub.
    """
    expanded = line.expandtabs(4)
    return LIST_ITEM_START.match(expanded) or LIST_ITEM_START.match(expanded + " ")


def _is_list_continuation(line, content_indent):
    if not line.strip():
        return True
    if LIST_ITEM_START.match(line):
        return False
    return len(line[:len(line) - len(line.lstrip(" \t"))].expandtabs(4)) >= content_indent


def _split_table_row(line):
    """Retorna as células de tabela aparadas e suas colunas de origem baseadas em zero.

    Uma linha precisa de um pipe inicial ou final, ou de um pipe entre duas células.
    Pipes escapados ficam em sua célula. Isto implementa deliberadamente apenas o formato
    comum de tabela Markdown; é suficiente para distinguir uma tabela de
    prosa que por acaso contém um pipe.
    """
    left = len(line) - len(line.lstrip())
    right = len(line.rstrip())
    content = line[left:right]
    if "|" not in content:
        return None
    edge_pipe = False
    if content.startswith("|"):
        content = content[1:]
        left += 1
        edge_pipe = True
    if content.endswith("|"):
        content = content[:-1]
        edge_pipe = True
    raw_cells = re.split(r"(?<!\\)\|", content)
    if len(raw_cells) < 2 and not edge_pipe:
        return None

    cells = []
    column = left
    for raw_cell in raw_cells:
        leading = len(raw_cell) - len(raw_cell.lstrip())
        cells.append((raw_cell.strip(), column + leading))
        column += len(raw_cell) + 1
    return cells


def _markdown_table_cells(lines):
    """Mapeia linhas comuns de tabela Markdown para suas células de prosa.

    A linha separadora ancora a detecção, para que prosa com pipe não seja
    tratada como tabela. Os estilos de tabela com e sem pipe inicial são
    aceitos. Como no GFM, o cabeçalho e o separador devem ter o mesmo número de
    células, mas uma linha do corpo pode ter menos ou mais. Uma linha sem pipe encerra
    a tabela.
    """
    table_cells = {}
    index = 1
    while index < len(lines):
        separator = _split_table_row(lines[index])
        header = _split_table_row(lines[index - 1])
        if (not separator or not header or len(separator) != len(header)
                or not all(TABLE_SEPARATOR_CELL.fullmatch(cell)
                           for cell, _ in separator)):
            index += 1
            continue

        table_cells[index - 1] = header
        table_cells[index] = []
        index += 1
        while index < len(lines):
            row = _split_table_row(lines[index])
            if not row:
                break
            table_cells[index] = row
            index += 1
    return table_cells


def _dangling_conjunction_findings(text, filename):
    lines = text.splitlines()
    findings = []
    fence = None
    # O recuo de conteúdo do item de lista cuja linha de marcador abriu FENCE (0: nenhum). No
    # GitHub, essa cerca termina junto com o item, no máximo.
    fence_container = 0
    # Verdadeiro após uma cerca na linha de um marcador de lista (veja abaixo). A partir daí, uma
    # cerca que abre em um item de lista termina junto com o item, como no GitHub. Antes disso, essa
    # cerca pode continuar após o item, como nas versões anteriores desta passagem, então um
    # documento sem cerca em linha de marcador mantém seus achados.
    marker_fences = False
    # O bloco HTML aberto fora do laço de itens abaixo, como _html_block_step o retorna,
    # o recuo de conteúdo do item de lista que o contém (0: nenhum item), e se
    # o GitHub mostra seu texto.
    html_block, html_container, html_shows = None, 0, False
    # Os recuos de conteúdo dos itens de lista que ainda podem conter uma linha, do mais externo para o mais interno.
    open_items = []
    # Um parágrafo está aberto antes da linha: uma linha de texto com menos recuo o continua
    # (uma linha preguiçosa). PARAGRAPH_INDENT é o recuo de conteúdo do item de lista que contém
    # o parágrafo (0: nenhum item), ou None em uma citação. Como no cmark-gfm, o tipo 7 não pode
    # interromper o parágrafo em uma linha que também está nesse item.
    in_paragraph, paragraph_indent = False, None

    def close_items(indent):
        """Uma linha com INDENT encerra os itens de lista com recuo de conteúdo maior."""
        while open_items and open_items[-1] > indent:
            open_items.pop()

    index = 0
    while index < len(lines):
        line = lines[index]
        if (fence is not None and fence_container and line.strip(" \t")
                and _indent_width(line) < fence_container):
            fence = None
        if _fence_ends_with_quote(fence, line):
            # A citação da cerca terminou: avalie esta linha como qualquer outra.
            fence = None
        if fence is None:
            fence_container = 0
            # Uma linha com menos recuo que o item que contém o bloco encerra o item,
            # e o bloco nele. O GitHub ainda oculta o texto após um comentário aberto até
            # "-->", como no laço de itens abaixo.
            if (html_block is not None and html_block is not HTML_COMMENT_END
                    and line.strip(" \t") and _indent_width(line) < html_container):
                html_block = None
            open_block = html_block
            continues = (in_paragraph and paragraph_indent is not None
                         and _indent_width(line) >= paragraph_indent)
            # Um bloco começa no recuo do item de lista que contém a linha, e não no
            # início da linha.
            line_indent = _indent_width(line)
            block_indent = next((indent for indent in reversed(open_items)
                                 if indent <= line_indent), 0)
            block_line = line.expandtabs(4)[block_indent:]
            in_html, html_block = _html_block_step(html_block, block_line, continues)
            if in_html and open_block is None:
                close_items(line_indent)
                html_container = open_items[-1] if open_items else 0
                html_shows = _block_shows_text(html_block, block_line)
            # Um bloco HTML contém texto literal: nenhuma cerca abre nele, e fora de itens de lista
            # nenhum item de lista começa nele. Em um item de lista, o texto que o GitHub mostra no
            # bloco é texto do item, então um marcador de lista ali inicia um item, como antes. O
            # bloco continua aberto após esse item, então uma linha de cerca nele ainda é texto. A
            # linha que encerra o bloco está no bloco, então nenhum item começa nela.
            if (in_html and open_block is not None and html_block is not None
                    and html_shows and html_container and LIST_ITEM_START.match(line)):
                in_html = False
            if in_html:
                in_paragraph = False
                index += 1
                continue
        is_fence, fence = _fence_step(fence, line)
        if is_fence or fence:
            if is_fence and fence is not None:
                close_items(_indent_width(line))
                if marker_fences and open_items:
                    fence_container = open_items[-1]
            in_paragraph = False
            index += 1
            continue
        start = LIST_ITEM_START.match(line)
        if not start:
            # Uma linha em branco tem apenas espaços e tabulações: um espaço sem quebra é texto. Uma linha
            # só com marcadores de citação é vazia na sua citação.
            depth, content = _strip_quotes(line.expandtabs(4))
            # Um sublinhado setext no contêiner do parágrafo o transforma em cabeçalho,
            # então o parágrafo termina. Como linha preguiçosa, é texto (CommonMark 4.3).
            underline = (in_paragraph and paragraph_indent is not None and not depth
                         and _indent_width(line) >= paragraph_indent
                         and SETEXT_UNDERLINE.match(content))
            text_line = (bool(content.strip(" \t")) and not NO_PARAGRAPH.match(content)
                         and not underline)
            # Um marcador de lista seguido de tabulação inicia um item no GitHub. A passagem não lê
            # item ali, como antes, mas um bloco HTML após a linha do marcador pode estar nesse
            # item, então seu recuo de conteúdo vai para a pilha, e o texto da linha é um
            # parágrafo no item. Como linha de parágrafo, inicia um item somente onde um
            # item de lista pode interromper o parágrafo. Após uma cerca em linha de marcador, um
            # marcador sem nada depois também é esse tipo de item (um item vazio).
            tab_item = (None if depth or underline or NO_PARAGRAPH.match(content)
                        else _tab_item(line) if marker_fences
                        else LIST_ITEM_START.match(line.expandtabs(4)))
            if (tab_item and in_paragraph and paragraph_indent is not None
                    and _indent_width(line) >= paragraph_indent):
                tab_marker = tab_item.group("marker")
                if ((tab_marker[:-1].isdigit() and tab_marker[:-1].lstrip("0") != "1")
                        or not tab_item.group("body").strip(" \t")):
                    tab_item = None
            if line.strip(" \t") and not (in_paragraph and text_line and not depth):
                close_items(_indent_width(line))
                paragraph_indent = None if depth else (open_items[-1] if open_items else 0)
            if tab_item:
                close_items(len(tab_item.group("indent")))
                # Um item vazio, ou código indentado após cinco ou mais colunas, não contém
                # parágrafo, e o conteúdo começa uma coluna após o marcador.
                no_paragraph = (len(tab_item.group("gap")) > 4
                                or not tab_item.group("body").strip(" \t"))
                paragraph_indent = (tab_item.end("marker") + 1 if no_paragraph
                                    else tab_item.start("body"))
                # Um item vazio termina em uma linha em branco após seu marcador (veja abaixo).
                if (tab_item.group("body").strip(" \t")
                        or (index + 1 < len(lines) and lines[index + 1].strip(" \t"))):
                    open_items.append(paragraph_indent)
                text_line = (text_line and not no_paragraph
                             and not NO_PARAGRAPH.match(tab_item.group("body")))
                # Um bloco HTML ou uma cerca pode começar na linha do marcador, no item.
                if not no_paragraph and html_block is None:
                    tab_body = tab_item.group("body")
                    tab_fence = _fence_step(None, " " * paragraph_indent + tab_body)[1]
                    tab_html, html_block = _html_block_step(None, tab_body, False)
                    if tab_fence is not None:
                        fence, fence_container = tab_fence, paragraph_indent
                        marker_fences = True
                        html_block, text_line = None, False
                    elif tab_html:
                        html_container = paragraph_indent
                        html_shows = _block_shows_text(html_block, tab_body)
                        text_line = False
            in_paragraph = text_line
            index += 1
            continue

        # Um item de lista que começa com um número diferente de 1, e um item de lista vazio,
        # não pode interromper um parágrafo (CommonMark 5.2): o GitHub lê a linha como texto do
        # parágrafo. Um item "-" vazio ali é um sublinhado setext, então o parágrafo
        # termina. A passagem ainda lê as linhas do item, mas sem nenhum bloco HTML nelas
        # (são texto de parágrafo), e após o item o parágrafo continua aberto em seu
        # contêiner. O item não fica aberto para linhas seguintes.
        marker, body = start.group("marker"), start.group("body")
        outer_paragraph = (in_paragraph and paragraph_indent is not None
                           and _indent_width(line) >= paragraph_indent
                           and ((marker[:-1].isdigit() and marker[:-1].lstrip("0") != "1")
                                or (not body.strip(" \t") and marker != "-")))
        outer_indent = paragraph_indent
        # Um item "-" vazio ali é um sublinhado setext no GitHub: nenhum item.
        underline = (in_paragraph and paragraph_indent is not None
                     and _indent_width(line) >= paragraph_indent
                     and marker == "-" and not body.strip(" \t"))
        close_items(len(start.group("indent")))
        # Após cinco ou mais espaços, o texto é código indentado, e a coluna de conteúdo
        # fica um espaço após o marcador (CommonMark 5.2).
        gap = len(start.group("gap"))
        if gap > 4 and body.strip(" \t"):
            gap = 1
        content_indent = len(start.group("indent")) + len(start.group("marker")) + gap
        # Um marcador de lista em um bloco HTML aberto ao redor do item é texto do bloco no
        # GitHub, então o item não fica aberto para linhas seguintes (veja o laço de itens abaixo).
        # Após cinco ou mais colunas, ou em um item vazio, o conteúdo do item começa
        # uma coluna após o marcador (CommonMark 5.2), então um bloco HTML ali está nele.
        # Uma tabulação no intervalo vai até a próxima parada de tabulação. Código indentado não é parágrafo.
        expanded = LIST_ITEM_START.match(line.expandtabs(4))
        # Após cinco ou mais colunas, o corpo não é texto de item: é código indentado, ou
        # texto de um parágrafo fora de itens de lista. Em um bloco HTML aberto, e em um
        # parágrafo de item de lista, é texto do item.
        code_body = (len(expanded.group("gap")) > 4 and html_block is None
                     and not (outer_paragraph and outer_indent))
        # Após código indentado, também com uma tabulação no intervalo, uma linha do item pode iniciar um
        # bloco HTML a partir de uma coluna após o marcador (CommonMark 5.2), ou None: a partir do
        # recuo de conteúdo. Uma linha com quatro ou mais colunas a mais é código indentado.
        html_column = expanded.end("marker") + 1 if code_body else None
        # A coluna de conteúdo do item no GitHub, para uma cerca no item (veja a
        # etapa da cerca abaixo), ou None. Um item vazio termina em uma linha em branco após seu marcador,
        # então não contém linhas posteriores.
        fence_column = None
        if not outer_paragraph and not underline and html_block is None:
            item_indent = expanded.start("body")
            if code_body or not body.strip(" \t"):
                item_indent = expanded.end("marker") + 1
            if body.strip(" \t") or (index + 1 < len(lines) and lines[index + 1].strip(" \t")):
                open_items.append(item_indent)
                fence_column = item_indent
        # Um bloco HTML pode começar na linha do marcador. Ele está no item, e
        # termina quando o item termina. Após cinco ou mais espaços, o texto é código indentado.
        body_html, item_html, item_shows = False, None, False
        # Uma cerca também pode abrir na linha do marcador. Ela está no item, e termina
        # junto com o item, no máximo.
        body_fence = None
        # Em um bloco HTML aberto ao redor do item, o corpo é texto desse bloco.
        if html_block is None and not outer_paragraph and len(start.group("gap")) <= 4:
            # Após cinco ou mais colunas (uma tabulação vai até a próxima parada), o texto é
            # código indentado, não uma cerca.
            if not code_body:
                body_fence = _fence_step(None, " " * content_indent + body)[1]
            marker_fences = marker_fences or body_fence is not None
            if body_fence is None:
                body_html, item_html = _html_block_step(None, body, False)
                item_shows = _block_shows_text(item_html, body)
            else:
                # O item contém a cerca a partir da coluna onde seu corpo começa, também
                # após uma tabulação no intervalo, e termina com a primeira linha com menos recuo.
                content_indent = expanded.start("body")
        item_paragraph = outer_paragraph or (bool(body.strip(" \t")) and not body_html
                                             and body_fence is None and not code_body
                                             and not NO_PARAGRAPH.match(body))
        # Um bloco de código ou texto oculto que permanece aberto não mostra texto de item (veja abaixo),
        # e a linha que abre uma cerca, ou código indentado após o marcador, não é texto de item
        # texto.
        item_lines = ([] if (item_html and not item_shows) or body_fence or code_body
                      else [(index, body)])
        next_index = index + 1
        # A cerca do item, e o recuo de conteúdo do item (ou do item aninhado
        # item, veja abaixo) quando a cerca abriu na linha do seu marcador (senão 0).
        item_fence, fence_indent = body_fence, content_indent if body_fence else 0
        # O recuo de conteúdo do item aninhado que contém o bloco HTML aberto do
        # item (um marcador de lista seguido de tabulação, veja abaixo), ou None.
        nested_indent = None
        # A coluna de conteúdo de um item aninhado vazio, ou de um item aninhado com
        # código indentado após seu marcador (veja abaixo), para uma cerca nele, ou None.
        nested_fence = None
        # Uma lista aninhada que o GitHub inicia neste item (veja abaixo) é o último bloco do
        # item: o item não tem parágrafo próprio, então um item vazio ou qualquer número
        # pode iniciar um item aninhado ali. nested_code: o item aninhado não tem parágrafo
        # (está vazio, ou contém código indentado), então nenhuma linha preguiçosa o continua.
        nested_list = nested_code = False
        while next_index < len(lines):
            candidate = lines[next_index]
            # Um bloco HTML aberto ao redor deste item (um marcador de lista nele iniciou o item,
            # veja acima) continua sobre as linhas do item, como texto bruto do item, até uma
            # linha em branco, seu padrão de fim ou uma linha com menos recuo que seu contêiner.
            if html_block is not None:
                if candidate.strip(" \t") and _indent_width(candidate) < html_container:
                    html_block = None
                else:
                    in_outer_html, html_block = _html_block_step(html_block, candidate, False)
                    if html_block is None:
                        # O bloco terminou. O GitHub lê as próximas linhas em seu contêiner.
                        content_indent = html_container
                    if in_outer_html:
                        # A linha que encerra o bloco está nele, também após um marcador de lista.
                        if (html_block is not None
                                and not _is_list_continuation(candidate, content_indent)):
                            break
                        item_lines.append((next_index, candidate))
                        item_paragraph = False
                        next_index += 1
                        continue
            if _fence_ends_with_quote(item_fence, candidate):
                # A citação da cerca terminou: avalie esta linha como qualquer outra.
                item_fence = None
            if nested_list and candidate.strip(" \t"):
                column = nested_indent if nested_indent is not None else nested_fence
                if column is not None and _indent_width(candidate) >= column:
                    # Uma linha do item aninhado: código indentado continua, texto é parágrafo.
                    if nested_fence is not None and nested_code:
                        nested_code = _indent_width(candidate) >= nested_fence + 4
                elif not _tab_item(candidate):
                    # Uma linha fora do item aninhado encerra a lista aninhada, a menos que continue
                    # o parágrafo do item aninhado (uma linha preguiçosa) ou inicie o
                    # próximo item aninhado. A linha está neste item, não em um parágrafo, então
                    # qualquer bloco começa ali, inclusive um bloco HTML do tipo 7.
                    text = (" " * max(0, _indent_width(candidate) - content_indent)
                            + candidate.lstrip(" \t"))
                    nested_list = (item_paragraph and not nested_code
                                   and not NO_PARAGRAPH.match(text)
                                   and not text.lstrip(" ").startswith(">")
                                   and not _fence_step(None, text)[0]
                                   and not _html_block_step(None, text, False)[0])
            # Uma linha com menos recuo que o item aninhado (veja abaixo) encerra esse item, e
            # o bloco HTML nele. O GitHub ainda oculta um comentário aberto até "-->".
            if (nested_indent is not None and candidate.strip(" \t")
                    and _indent_width(candidate) < nested_indent):
                nested_indent = None
                if item_html is not HTML_COMMENT_END:
                    item_html = None
            if (nested_fence is not None and candidate.strip(" \t")
                    and _indent_width(candidate) < nested_fence):
                nested_fence = None
            # Uma cerca a partir da linha de um marcador termina junto com seu item, no máximo.
            if (item_fence is not None and fence_indent and candidate.strip(" \t")
                    and _indent_width(candidate) < fence_indent):
                item_fence, fence_indent = None, 0
            if item_html is HTML_COMMENT_END:
                # O GitHub oculta o texto desde "<!--" até "-->", também sobre o fim do
                # item e sobre os próximos itens. O texto após "-->" passa a fazer parte deste item. Nenhum
                # item, bloco ou cerca começa no comentário.
                end = HTML_COMMENT_END.search(candidate)
                if end:
                    item_html = None
                    # espaços mantêm as colunas
                    item_lines.append((next_index, " " * end.end() + candidate[end.end():]))
                item_paragraph = False
                next_index += 1
                continue
            in_html = hidden = False
            if item_fence is None and not outer_paragraph:
                if candidate.strip() and _indent_width(candidate) < content_indent:
                    item_html = None  # a linha encerra o item, e o bloco HTML nele
                else:
                    # O item contém suas linhas a partir do recuo de conteúdo, e o
                    # item aninhado a partir do seu recuo de conteúdo.
                    open_block = item_html
                    rest = candidate.expandtabs(4)[nested_indent or html_column or content_indent:]
                    line_paragraph = item_paragraph
                    # Um marcador de lista seguido de tabulação não inicia item para a passagem, como
                    # antes: sua linha é uma linha deste item. No GitHub ele inicia um item aninhado,
                    # e um bloco HTML pode começar em sua linha, nesse item (como no
                    # ramo de texto acima). Um número diferente de 1 não pode interromper o parágrafo.
                    # Um item vazio (também sem nada após o marcador), e um item com
                    # código indentado após cinco ou mais colunas, mantêm suas linhas a partir de uma
                    # coluna após o marcador no GitHub. A passagem mantém essa coluna somente para
                    # uma cerca no item (veja a etapa da cerca abaixo). Um item vazio não pode
                    # interromper o parágrafo também (um "-" vazio é um sublinhado setext), e
                    # termina em uma linha em branco após seu marcador. Após um item aninhado, o
                    # parágrafo é o do item aninhado (veja nested_list acima).
                    nested = (None if open_block is not None or LIST_ITEM_START.match(candidate)
                              else _tab_item(candidate))
                    empty = nested is not None and not nested.group("body").strip(" \t")
                    own_paragraph = item_paragraph and not nested_list
                    if (nested and (empty or len(nested.group("gap")) > 4)
                            and not (own_paragraph and (empty or (
                                nested.group("marker")[:-1].isdigit()
                                and nested.group("marker")[:-1].lstrip("0") != "1")))
                            and not (empty and not (next_index + 1 < len(lines)
                                                    and lines[next_index + 1].strip(" \t")))):
                        nested_fence = nested.end("marker") + 1
                        nested_list = nested_code = True
                    elif (nested and len(nested.group("gap")) <= 4
                            and nested.group("body").strip(" \t")):
                        nested_marker = nested.group("marker")
                        if not (own_paragraph and nested_marker[:-1].isdigit()
                                and nested_marker[:-1].lstrip("0") != "1"):
                            nested_list, nested_code = True, False
                            nested_indent = nested.start("body")
                            nested_body = nested.group("body")
                            item_fence = _fence_step(None, " " * nested_indent + nested_body)[1]
                            if item_fence is not None:
                                fence_indent, marker_fences = nested_indent, True
                            elif _html_block_step(None, nested_body, False)[0]:
                                rest, line_paragraph = nested_body, False
                    in_html, item_html = _html_block_step(open_block, rest, line_paragraph)
                    if in_html and open_block is None:
                        item_shows = _block_shows_text(item_html, rest)
                    # Um bloco <pre> contém código, e o GitHub oculta um comentário e um bloco "<?", "<!X"
                    # ou CDATA. Como em uma cerca, as linhas desse bloco, desde sua
                    # primeira linha até a última, não são texto de item, e nenhum item de lista
                    # começa ali. A última linha pode mostrar texto após o fim do bloco.
                    # (Um padrão de fim aberto não é None nem False.)
                    hidden = bool(item_html) and not item_shows
            if hidden:
                item_paragraph = False
                next_index += 1
                continue
            # Uma linha fora do item o encerra, também quando abre uma cerca. A linha que encerra
            # um bloco HTML do item está no bloco, também após um marcador de lista.
            if (item_fence is None and not _is_list_continuation(candidate, content_indent)
                    and not (in_html and item_html is None)):
                break
            # Delimitadores de cerca são marcadores de estado, não linhas de item relevantes.
            # Em um bloco HTML, uma linha de cerca é texto.
            if not in_html:
                is_fence, item_fence = _fence_step(item_fence, candidate)
                if item_fence is None:
                    fence_indent = 0
                elif is_fence and marker_fences and not outer_paragraph:
                    # Após uma cerca em linha de marcador, uma cerca termina junto com seu item (veja acima).
                    fence_indent = nested_indent if nested_indent is not None else content_indent
                    # No GitHub, o item contém suas linhas a partir de sua coluna de conteúdo: uma coluna
                    # após o marcador em um item vazio ou após código indentado, e após uma tabulação
                    # no intervalo, na próxima parada de tabulação. Uma linha de cerca a partir dessa coluna, com
                    # menos de quatro colunas a mais de recuo, é cerca do item ali. Uma cerca
                    # com menos recuo encerra o item, e a cerca abre depois dele.
                    # Em tal item aninhado, vazio ou com código indentado, a coluna é a
                    # do item aninhado (veja acima).
                    item_column = fence_column if nested_fence is None else nested_fence
                    if nested_indent is None and item_column is not None:
                        if item_column <= _indent_width(candidate) < item_column + 4:
                            fence_indent = item_column
                        elif _indent_width(candidate) < item_column:
                            item_fence, fence_indent = None, 0
                            break
                if is_fence or item_fence:
                    item_paragraph = False
                    next_index += 1
                    continue
            item_lines.append((next_index, candidate))
            item_paragraph = (not in_html and bool(candidate.strip(" \t"))
                              and not NO_PARAGRAPH.match(
                                  candidate.expandtabs(4)[nested_indent or content_indent:]))
            next_index += 1
        # Um marcador de lista em um bloco do item cujo texto o GitHub mostra encerra o item, como
        # antes, mas no GitHub o bloco continua. Repasse-o, para que as linhas após o
        # próximo item ainda estejam nele.
        if (item_html is not None and next_index < len(lines)
                and LIST_ITEM_START.match(lines[next_index])
                and _indent_width(lines[next_index]) >= content_indent):
            html_block, html_container, html_shows = item_html, content_indent, item_shows
        # A linha após o item pode continuar o último parágrafo do item.
        in_paragraph = item_paragraph
        paragraph_indent = outer_indent if outer_paragraph else content_indent

        meaningful = []
        for line_index, item_line in item_lines:
            # Preserva os trechos de código como operandos neutros, ignorando seu conteúdo.
            cleaned = INLINE_CODE.sub(" CODE ", item_line).strip()
            if cleaned:
                meaningful.append((line_index, cleaned))
        if meaningful:
            end_line_index, end_line = meaningful[-1]
            conjunction = CONJUNCTION_END.search(end_line)
        else:
            end_line_index, end_line, conjunction = None, None, None
        if conjunction:
            if end_line_index == index:
                finding_line = index + 1
                finding_col = start.start("marker") + 1
            else:
                raw_end_line = next(
                    raw for line_index, raw in item_lines
                    if line_index == end_line_index
                )
                masked_end_line = INLINE_CODE.sub(
                    lambda match: " " * len(match.group(0)), raw_end_line
                )
                raw_conjunction = CONJUNCTION_END.search(masked_end_line)
                finding_line = end_line_index + 1
                finding_col = raw_conjunction.start() + 1 if raw_conjunction else 1
            findings.append({
                "file": filename,
                "line": finding_line,
                "col": finding_col,
                "rule": "dangling-conjunction",
                "level": "advisory-free",
                "match": end_line,
                "message": "O item de lista termina com uma conjunção (e, ou). Complete o item ou junte-o ao item seguinte.",
            })
        index = next_index
    return findings


# Uma linha de front matter YAML: uma chave, um item de lista, uma linha indentada ou um comentário.
# Uma chave é citada, ou uma palavra simples que não começa com indicador YAML; ": "
# ou ":" no fim da linha a encerra. Uma chave simples com espaço é válida
# em YAML, mas prosa como "Step 1: run it" parece igual, então é Markdown.
_YAML_KEY = (r"""(?:"(?:[^"\\]|\\.)*"|'(?:[^']|'')*'|[^\s#'"\[\]{},&*!|>%@`-]\S*?)"""
             r"[ \t]*:(?:[ \t]|$)")
FRONT_MATTER_KEY = re.compile(_YAML_KEY)
FRONT_MATTER_LINE = re.compile(_YAML_KEY + r"|-(?:[ \t]|$)|[ \t]+\S|#")
# A chave "description", simples ou entre aspas.
DESCRIPTION_KEY = re.compile(r"""(?:description|"description"|'description')[ \t]*:(?:[ \t]+|$)""")
# Um indicador de escalar em bloco ("|", ">-", "|2+"), com um comentário opcional.
BLOCK_SCALAR = re.compile(r"[|>][1-9+-]{0,2}(?:[ \t]+#.*)?")
# Um comentário YAML em um escalar simples: "#" no início ou após um espaço ou tabulação.
YAML_COMMENT = re.compile(r"(?:^|[ \t])#")


def _closing_quote(text, quote):
    """Retorna o índice da QUOTE que fecha um escalar YAML citado em TEXT, ou None.

    Em aspas simples, '' é uma aspa. Em aspas duplas, uma barra invertida escapa o
    próximo caractere.
    """
    pos = 0
    while pos < len(text):
        if quote == '"' and text[pos] == "\\":
            pos += 2
            continue
        if text[pos] == quote:
            if quote == "'" and text[pos + 1:pos + 2] == "'":
                pos += 2
                continue
            return pos
        pos += 1
    return None


def _scalar_pieces(value, parts):
    """Retorna as partes de prosa de um escalar YAML como (índice da linha, coluna, texto).

    VALUE é o texto após a chave. PARTS são as linhas do escalar com
    seu índice de linha e a coluna de seu texto, a linha da chave primeiro quando
    VALUE não está vazio. Um escalar em bloco ("|", ">-") mantém cada linha posterior até
    uma com menos recuo que a primeira, também um "#". Um escalar citado termina em
    sua aspa de fechamento. Um escalar simples termina em um comentário. Um comentário após o
    escalar não é prosa.
    """
    pieces = []
    if BLOCK_SCALAR.fullmatch(value):
        # A primeira linha define o recuo. Uma linha com menos recuo, como um
        # comentário, encerra o escalar.
        for piece in parts[1:]:
            if piece[1] < parts[1][1]:
                break
            pieces.append(piece)
    elif value[:1] in ("'", '"'):
        index, column, text = parts[0]
        parts = [(index, column + 1, text[1:])] + parts[1:]
        for index, column, text in parts:
            close = _closing_quote(text, value[0])
            pieces.append((index, column, text if close is None else text[:close]))
            if close is not None:
                break
    else:
        for index, column, text in parts:
            comment = YAML_COMMENT.search(text)
            pieces.append((index, column, text if comment is None else text[:comment.start()]))
            if comment is not None:
                break
    return [piece for piece in pieces if piece[2].strip()]


def _front_matter(text):
    """Encontra um bloco inicial de front matter YAML.

    Retorna (text, description): TEXT com o bloco apagado, para que os números de linha
    continuem corretos, e o valor de sua chave "description:" como partes (índice da linha,
    coluna, texto). O bloco só conta quando sua primeira linha que não é
    comentário é uma chave, e toda linha é uma chave, um item de lista, uma
    linha indentada, um comentário ou uma linha em branco. Caso contrário é Markdown: uma quebra
    temática, prosa e uma segunda quebra temática. Só a description é prosa, porque
    os agentes agem com base nela.
    """
    lines = text.splitlines()
    if not lines or lines[0].rstrip() != "---":
        return text, []
    for end in range(1, len(lines)):
        if lines[end].rstrip() == "---":
            break
    else:
        return text, []
    body = [line for line in lines[1:end] if line.strip()]
    content = [line for line in body if not line.startswith("#")]
    if (body and (not content or not FRONT_MATTER_KEY.match(content[0]))
            or not all(FRONT_MATTER_LINE.match(line) for line in body)):
        return text, []
    pieces = []
    # "description" entre aspas é a mesma chave. A primeira chave conta: uma linha posterior que
    # começa com a chave pode estar em um valor entre aspas que continua por várias linhas.
    for index in range(1, end):
        key = DESCRIPTION_KEY.match(lines[index])
        if key:
            break
    else:
        index = end
    if index < end:
        value = lines[index][key.end():].rstrip()
        parts = [(index, key.end(), value)] if value else []
        for later in range(index + 1, end):
            line = lines[later]
            if line.strip() and line[0] not in " \t":
                break
            lead = len(line) - len(line.lstrip(" \t"))
            if line[lead:].rstrip():
                parts.append((later, lead, line[lead:].rstrip()))
        pieces = _scalar_pieces(value, parts)
    return "\n" * (end + 1) + "\n".join(lines[end + 1:]), pieces


def lint(text, filename="<stdin>"):
    text, description = _front_matter(text)
    findings = []
    words_total = 0
    fence = None
    html_block = None
    html_depth = 0
    in_paragraph = False
    # recuo de conteúdo do item de lista aberto, então suas linhas indentadas não são código
    list_indent = 0
    # recuos de conteúdo dos itens que contêm o item aberto
    list_stack = []
    # recuo de conteúdo do item de lista que contém a cerca aberta, ou 0
    fence_item_indent = 0
    # comprimento da sequência de crases de um trecho de código aberto entre linhas, ou 0
    open_span = 0
    paragraph_depth = 0
    # (número da linha, coluna) onde um link de uma linha anterior termina, ou None
    link_end = None
    html_containers = []
    lines = text.splitlines()
    table_cells = _markdown_table_cells(lines)
    # primeira ocorrência de cada membro de grupo de sinônimos: (group_idx, base) -> (linha, col, match)
    seen_synonyms = {}
    # linhas de prosa consecutivas formam um bloco, então frases quebradas são contadas uma vez
    block = []
    blocks = []  # os blocos, lidos após a última linha
    # o parágrafo da linha atual, onde o GitHub lê as sequências de ênfase
    paragraph = 0
    # Uma linha do item de lista aberto inicia um bloco HTML, um cabeçalho, uma
    # quebra temática ou uma citação. O GitHub encerra a lista na próxima linha
    # com menos recuo, e o laço principal pode ler essa linha como texto do
    # item ou como linha da mesma citação. Ou o laço principal encerra a lista em uma
    # linha indentada que o GitHub mantém em um item.
    unsure_list = False
    list_depth = 0  # o nível de citação do item de lista aberto
    unquoted = ""  # a linha anterior, após seu prefixo de citação
    in_quote = False
    after_boundary = True

    # o índice final e o índice da sequência de crases do parágrafo que contém a linha atual
    span_end, span_runs = -1, {}

    def flush():
        if block:
            blocks.append(block[:])
        block.clear()

    def check(lineno, segment, source_column, line, skip, is_table,
              add_to_block=True, hidden=(), wraps=False, unsure=False):
        nonlocal words_total
        words_total += len(line.split())
        for rule_id, level, pattern, msg in RULES:
            for m in pattern.finditer(line):
                # o modal pode terminar a linha anterior: "may" / "have failed"
                before = (block[-1][2] + " " if block else "") + line[skip:m.start()]
                if rule_id == "present-perfect" and MODAL_PERFECT_PREFIX.search(before):
                    continue
                findings.append({"file": filename, "line": lineno,
                                 "col": source_column + m.start() + 1,
                                 "rule": rule_id, "level": level,
                                 "match": m.group(0), "message": msg})
        # Substitui nomes de arquivo com espaços por espaços do mesmo tamanho, para que as colunas continuem corretas.
        named = FILE_NAME.sub(lambda found: " " * len(found.group(0)), line)
        for gi, group in enumerate(SYNONYM_GROUPS):
            for base in group:
                if (gi, base) in seen_synonyms:
                    continue
                m = _word_re(base).search(named)
                if m:
                    seen_synonyms[(gi, base)] = (
                        lineno, source_column + m.start() + 1, m.group(0)
                    )
        # Este sinalizador afeta apenas blocos de frases; as verificações de regra ainda leem a linha.
        if add_to_block and line[skip:].strip():
            block.append((lineno, source_column + skip, line[skip:],
                          _emphasis_view(segment, line, hidden)[skip:], paragraph, wraps, unsure))

    # A description no front matter é um único parágrafo de prosa.
    span = 0
    values = [piece[2] for piece in description]
    last_piece = {}  # a última parte com uma sequência de cada tamanho
    for piece_index, piece_value in enumerate(values):
        for m in BACKTICK_RUN.finditer(piece_value):
            last_piece[len(m.group())] = piece_index
    piece_end = None  # (parte, coluna) onde um link de uma parte anterior termina
    piece_brackets = [[], 0]
    piece_depth = 0  # as marcas "[" ainda abertas, para os autolinks do GFM
    for position, (index, column, value) in enumerate(description):
        skip = 0
        if piece_end and piece_end[0] > position:
            skip = len(value)  # a parte inteira está no título de um link
        elif piece_end and piece_end[0] == position:
            skip = piece_end[1]
        carry, hidden = [], []
        masked, span = _mask_code_spans(value, span, lambda run: last_piece.get(run, -1) > position, values, position + 1,
                                        0, skip, carry, piece_brackets, hidden)
        if carry:
            piece_end = (position + carry[0], carry[1])
        elif piece_end and piece_end[0] <= position:
            piece_end = None
        line = _mask_non_prose(masked, hidden)
        known = len(hidden)
        piece_depth = _gfm_autolinks(value, line, 0, piece_depth, hidden)
        # Um link não é prosa: seu ";" e suas palavras não são verificados.
        line = _fill(line, hidden[known:])
        check(index + 1, value, column, line, 0, False, hidden=hidden,
              wraps=_html_item_wraps(value, line, hidden, 0))
    flush()
    def closes_later(run):
        """Verdadeiro quando uma sequência de comprimento RUN fecha um trecho em uma linha posterior deste parágrafo."""
        nonlocal span_end, span_runs
        if not in_paragraph:
            return False
        if lineno > span_end:
            span_end, span_runs = _paragraph_runs(
                lines, lineno, paragraph_depth, list_indent, table_cells)
        return span_runs.get(run, -1) >= lineno

    for lineno, raw_line in enumerate(lines, 1):
        was_paragraph = in_paragraph
        new_paragraph = not was_paragraph or _breaks_paragraph(paragraph_depth, raw_line, list_indent)
        if new_paragraph:
            paragraph += 1
            open_span = 0
            open_brackets = [[], 0]  # as marcas "[" que podem abrir texto de link
            link_depth = 0  # as marcas "[" ainda abertas, para os autolinks do GFM
        if _fence_ends_with_quote(fence, raw_line):
            # A citação que contém a cerca terminou: avalie esta linha como qualquer outra.
            # Um item de lista que contém a cerca estava nessa citação, então também terminou.
            if fence_item_indent and fence[1] > 0:
                list_indent, list_stack = 0, []
            fence = None
        elif fence is not None and fence_item_indent:
            # Uma cerca em um item de lista termina onde o item termina: em uma linha com texto
            # e menos recuo que o conteúdo do item (#74).
            fence_rest = _strip_quotes(raw_line.expandtabs(4), fence[1])[1]
            if fence_rest.strip() and _indent_width(fence_rest) < fence_item_indent:
                fence = None
        in_html = False
        if fence is None:
            # Um bloco HTML pode estar em um bloco de citação. Termina quando sua citação termina. Um
            # bloco aberto remove somente seus próprios níveis ">": um ">" mais profundo é seu texto.
            if html_block is not None:
                line_depth, line_unquoted = _strip_quotes(raw_line.expandtabs(4), html_depth)
                if line_depth < html_depth:
                    html_block = None
            if html_block is None:
                line_depth, line_unquoted = _strip_quotes(raw_line.expandtabs(4))
            # Uma citação mais profunda inicia um bloco de citação, que um parágrafo fora dele não continua.
            continues = in_paragraph and line_depth <= paragraph_depth
            was_html = html_block is not None
            in_html, html_block = _html_block_step(html_block, line_unquoted, continues)
            if in_html and not was_html:
                html_depth = line_depth
        if in_html:
            # Um bloco HTML contém texto literal até terminar, então nenhuma cerca abre nele.
            is_fence = False
        else:
            # Uma cerca pode abrir na linha de um marcador de lista. Apaga esse marcador
            # somente nesta chamada, para que o restante da linha ainda seja um item de lista.
            fence_line = raw_line
            if fence is None:
                in_open_paragraph = (in_paragraph
                                     and _strip_quotes(raw_line.expandtabs(4))[0] == paragraph_depth)
                fence_line = _line_for_opening_fence(raw_line, in_open_paragraph, list_indent)
            was_open = fence is not None
            fence_depth, fence_rest = _strip_quotes(fence_line.expandtabs(4))
            if (not was_open and fence_line == raw_line
                    and _indent_width(fence_rest) >= (list_indent if fence_depth == list_depth else 0) + 4):
                # A quatro colunas além do conteúdo do item, uma linha de cerca não é cerca: é
                # código indentado, ou texto de parágrafo que pode encerrar um trecho de código ("2. ```"
                # antes dele).
                is_fence = False
            else:
                is_fence, fence = _fence_step(fence, fence_line)
            if fence is not None and not was_open:
                fence_item_indent = _fence_item_indent(fence_line, raw_line, fence, list_indent, list_depth)
                if fence_line != raw_line:
                    # A linha da cerca é ignorada abaixo, então abra aqui o item de lista dela:
                    # o texto após a cerca está nesse item, não é código indentado.
                    marker_indent = _indent_width(_strip_quotes(raw_line.expandtabs(4), fence[1])[1])
                    if list_indent and marker_indent >= list_indent:
                        list_stack.append(list_indent)
                    else:
                        while list_stack and list_stack[-1] >= fence_item_indent:
                            list_stack.pop()
                    list_indent, list_depth = fence_item_indent, fence[1]
        after_blank = not unquoted.strip()  # a linha anterior está em branco ou só tem marcador de citação
        # Um parágrafo fica aberto após uma linha de texto que nenhum outro bloco ocupa.
        # O estado do parágrafo lê a linha após seu prefixo de citação, então uma linha só com
        # marcadores de citação é vazia dentro da sua citação.
        depth, unquoted = _strip_quotes(raw_line.expandtabs(4))
        prev_depth = paragraph_depth
        # um sublinhado à esquerda do conteúdo do item aberto é uma linha preguiçosa, não um sublinhado
        underline = (in_paragraph and depth == paragraph_depth
                     and _indent_width(unquoted) >= list_indent
                     and SETEXT_UNDERLINE.match(unquoted))
        in_paragraph = bool(unquoted.strip() and not in_html and not is_fence and not fence
                            and not NO_PARAGRAPH.match(unquoted) and not underline)
        if not in_paragraph:
            paragraph_depth = 0
        elif (not was_paragraph or depth > paragraph_depth
              or (depth < paragraph_depth
                  and _breaks_paragraph(paragraph_depth, raw_line, list_indent))):
            paragraph_depth = depth
        # Uma linha preguiçosa com menos ">" mantém o nível do parágrafo. Um item de lista
        # com menos ">" não é linha preguiçosa: encerra a citação e inicia um parágrafo.
        if is_fence:
            flush()
            # Uma cerca dentro de uma citação não inicia a citação: um marcador de alerta após ela é texto.
            after_boundary = _strip_quotes(raw_line)[0] == 0
            continue
        if fence:
            continue
        # CommonMark 4.4: um bloco de código indentado. Não pode interromper um parágrafo.
        rest = _strip_quotes(raw_line.expandtabs(4))[1]
        indent = _indent_width(rest)
        # O recuo no nível de citação da lista: está antes de um ">" mais profundo.
        lead = _indent_width(_strip_quotes(raw_line.expandtabs(4), list_depth)[1])
        if unsure_list and not list_indent and after_blank and rest.strip() and not lead:
            unsure_list = False  # após uma linha em branco, uma linha sem recuo não está em nenhum item
        # A linha que encerra a lista também é incerta, a menos que uma linha em branco a encerre.
        unsure = unsure_list and not after_blank
        if rest.strip() and not in_html:
            if indent >= list_indent + 4:
                if not was_paragraph:
                    in_paragraph = False
                    continue
            else:
                # Uma linha de item define o recuo de conteúdo também após uma linha de texto ou
                # em uma lista apertada. Uma linha preguiçosa não encerra o item.
                item = _list_item(rest, list_indent, was_paragraph and depth == prev_depth)
                if item:
                    new_indent = len(item.group(0)) if item.group(3) else len(item.group(0)) + 1
                    code_first = len(item.group(3)) > 4 and rest[item.end():].strip()
                    if code_first:
                        # Mais de quatro espaços após o marcador: o conteúdo começa uma
                        # coluna depois dele, e a primeira linha é código indentado (CommonMark 5.2).
                        new_indent = len(item.group(1)) + len(item.group(2)) + 1
                    # Um item filho começa no recuo de conteúdo do item aberto ou
                    # mais profundo. Um irmão com marcador mais largo ("9." depois "10.") não é filho.
                    if list_indent and len(item.group(1)) >= list_indent:
                        list_stack.append(list_indent)
                    else:
                        while list_stack and list_stack[-1] >= new_indent:
                            list_stack.pop()
                    list_indent = new_indent
                    list_depth = depth
                    if code_first:
                        in_paragraph = False
                        continue
                elif indent < list_indent and not (was_paragraph and in_paragraph and depth <= prev_depth):
                    # Uma linha de volta ao recuo de um item pai retorna a esse item.
                    # Uma citação no item não tem recuo após seu ">", mas LEAD
                    # é o recuo antes dessa citação, então o item continua aberto.
                    # Somente uma linha de texto preguiçosa mantém o item aberto sem esse desempilhamento.
                    while list_indent and indent < list_indent and list_stack:
                        list_indent = list_stack.pop()
                    if indent < list_indent and lead < list_indent:
                        list_indent = 0
                        list_stack.clear()
                        unsure_list = lead > 0
                    if indent >= list_indent + 4 and not was_paragraph:
                        # Ao sair do item, a linha é código indentado.
                        in_paragraph = False
                        continue
        item_text = rest[ITEM_PREFIX.match(rest).end():]
        if (list_indent and indent < list_indent + 4
                and (depth > list_depth or item_text.startswith(">") or NO_PARAGRAPH.match(item_text)
                     or HTML_TYPE7.match(item_text) or any(start.match(item_text) for start, _ in HTML_BLOCK_KINDS))):
            unsure_list = True
        if HTML_BLOCK_TAG.match(raw_line.lstrip()):
            for tag in HTML_BLOCK_TAG.finditer(_mask_inline_code(raw_line)):
                name = tag.group(2).lower()
                if tag.group(1):
                    if name in html_containers:
                        while html_containers:
                            if html_containers.pop() == name:
                                break
                elif not tag.group().endswith("/>"):
                    html_containers.append(name)
        segments = table_cells.get(lineno - 1, [(raw_line, 0)])
        is_table = (lineno - 1) in table_cells
        quote = BLOCKQUOTE_PREFIX.match(raw_line)
        is_quote = bool(quote)
        # avalia os limites de bloco sobre o texto dentro de qualquer prefixo de citação
        content = raw_line[quote.end():] if quote else raw_line
        # um marcador de alerta do GitHub é um rótulo que fica sozinho, como um cabeçalho.
        # Aceite-o somente em uma citação sem recuo de um nível, após uma linha em branco,
        # uma cerca, ou no início do texto. Em outros lugares, um item de lista ou uma
        # linha de continuação preguiçosa pode conter a citação, e o GitHub mostra o marcador como
        # texto. Marcadores dentro de contêineres HTML também são texto simples.
        alert = (not html_containers and raw_line.startswith(">") and after_boundary
                 and quote.group().count(">") == 1
                 and GITHUB_ALERT.fullmatch(content.strip()))
        admonition_title = bool(ADMONITION_TITLE.match(content))
        standalone = STANDALONE_LINE.match(content) or admonition_title or alert
        if (is_table or not content.strip() or standalone
                or ANY_LIST_ITEM.match(content)
                # Uma continuação preguiçosa não tem ">" e ainda pertence ao
                # parágrafo aberto. Não divida a frase ali.
                or (is_quote != in_quote and new_paragraph)
                # uma citação mais profunda inicia um novo parágrafo, então o texto antes dela não é contexto
                or depth > prev_depth):
            flush()
        in_quote = is_quote
        after_boundary = not raw_line.strip()
        for segment, source_column in segments:
            if is_table:
                paragraph += 1  # uma célula de tabela é um parágrafo próprio
            hidden = []  # os preenchimentos de sublinhado e os autolinks, para a visão de ênfase
            if in_html:
                # um bloco HTML não tem links Markdown; pares de crases continuam apagados
                line = _mask_non_prose(_mask_inline_code(segment), hidden)
            elif is_table:
                # uma célula de tabela contém seus próprios trechos e links
                line = _mask_non_prose(_mask_code_spans(segment, 0, lambda run: False, hidden=hidden)[0],
                                       hidden)
            else:
                skip = 0
                if link_end and link_end[0] > lineno:
                    skip = len(segment)  # a linha inteira está no título de um link
                elif link_end and link_end[0] == lineno:
                    skip = link_end[1]
                carry = []
                masked, open_span = _mask_code_spans(segment, open_span, closes_later, lines, lineno,
                                                     paragraph_depth if in_paragraph else None,
                                                     skip, carry, open_brackets, hidden)
                if carry:
                    link_end = (lineno + carry[0], carry[1])
                elif link_end and link_end[0] <= lineno:
                    link_end = None
                line = _mask_non_prose(masked, hidden)
            # O prefixo de citação e o marcador de lista são marcação.
            skip = quote.end() if quote and not is_table else 0
            marker = None if is_table else ANY_LIST_ITEM.match(segment[skip:])
            if marker:
                skip += marker.end()
            known = len(hidden)
            if in_html or is_table:
                _gfm_autolinks(segment, line, skip, 0, hidden)
            else:
                link_depth = _gfm_autolinks(segment, line, skip, link_depth, hidden)
            # Um link não é prosa: seu ";" e suas palavras não são verificados.
            line = _fill(line, hidden[known:])
            check(
                lineno, segment, source_column, line, skip, is_table,
                add_to_block=not admonition_title, hidden=hidden,
                wraps=not (in_html or is_table) and _html_item_wraps(segment, line, hidden, skip),
                unsure=unsure or unsure_list,
            )
            if is_table:
                flush()  # cada célula de tabela é um bloco próprio
        if is_table:
            paragraph += 1  # uma linha após a tabela inicia um parágrafo
        if standalone:
            flush()
    flush()
    for prose, emphasis in zip(blocks, _block_emphasis(blocks)):
        findings.extend(_long_sentence_findings(prose, filename, emphasis))
        findings.extend(_wrapped_findings(prose, filename))
    # rotação de sinônimos: sinaliza cada membro após o primeiro, na sua primeira ocorrência
    for gi, group in enumerate(SYNONYM_GROUPS):
        present = [(seen_synonyms[(gi, b)], b) for b in group if (gi, b) in seen_synonyms]
        if len(present) > 1:
            present.sort()  # ordem do documento
            first_base = present[0][1]
            for (lineno, col, match), base in present[1:]:
                findings.append({"file": filename, "line": lineno, "col": col,
                                 "rule": "synonym-rotation", "level": "advisory-free",
                                 "match": match,
                                 "message": f"'{base}' e '{first_base}' nomeiam a mesma ação. Escolha um e use-o sempre."})
    findings.extend(_dangling_conjunction_findings(text, filename))
    findings.sort(key=lambda f: (f["line"], f["col"]))
    return findings, words_total


def report(findings, words_total, as_json, hard_count, baseline):
    rate = round(len(findings) * 100 / words_total, 1) if words_total else 0.0
    if as_json:
        print(json.dumps({"violations": findings, "count": len(findings),
                          "hard_count": hard_count, "baseline": baseline,
                          "words": words_total, "per_100_words": rate}, indent=2))
        return
    for f in findings:
        print(f"{f['file']}:{f['line']}:{f['col']} {f['rule']}: {f['message']} [{f['match']}]")
    print(f"\n{len(findings)} violações ({hard_count} rígidas, linha de base {baseline}), "
          f"{words_total} palavras, {rate} por 100 palavras")
    print("Ressalvas e modalidade (pode, poderia, deve, talvez) nunca são sinalizadas: o grau de certeza é conteúdo.")


def selftest():
    # O texto de exemplo dispara cada regra lexical (a).
    bad = ("O painel é removido; ative o job. "
           "Realize uma análise do log robusto. "
           "Temos recebido o relatório. "
           "Vamos estar enviando o arquivo. "
           "Vamos dar início ao processo.")
    bad_findings, _ = lint(bad)
    rules = {f["rule"] for f in bad_findings}
    for expected in ("semicolon", "passive-voice", "nominalization", "marketing-adjective",
                     "present-perfect", "gerundismo", "phrasal-verb"):
        assert expected in rules, (expected, bad_findings)
    # (b) infinitivo, subjuntivo, futuro do pretérito e substantivos não são tempo composto
    for text in ("A requisição pode ter falhado.", "Talvez tenha falhado.", "O arquivo tem dados.",
                 "Ele tem cuidado com isso.", "O job teria falhado."):
        findings, _ = lint(text)
        assert not any(f["rule"] == "present-perfect" for f in findings), (text, findings)
    # (c) adjetivos com acento no radical não são voz passiva; particípios em -ado/-ido são
    for text in ("O valor é válido.", "O processo é rápido.", "O valor é sólido."):
        findings, _ = lint(text)
        assert not any(f["rule"] == "passive-voice" for f in findings), (text, findings)
    for text in ("Os arquivos foram construídos ontem.", "O arquivo foi removido pelo agente.",
                 "O relatório foi feito."):
        findings, _ = lint(text)
        assert any(f["rule"] == "passive-voice" for f in findings), (text, findings)
    # (d) "pode estar falhando" é ressalva, não gerundismo
    findings, _ = lint("O serviço pode estar falhando.")
    assert not any(f["rule"] == "gerundismo" for f in findings), findings
    # (e) rotação de sinônimos: o segundo verbo do grupo é sinalizado; um verbo repetido não
    findings, _ = lint("Verifique o arquivo. Depois confira o log.")
    assert any(f["rule"] == "synonym-rotation" for f in findings), findings
    findings, _ = lint("Verifique o arquivo. Verifique o log.")
    assert not any(f["rule"] == "synonym-rotation" for f in findings), findings
    # (f) conjunção solta no fim de item de lista
    for text in ("- Defina o alvo e", "- Registre o resultado ou"):
        findings, _ = lint(text)
        assert any(f["rule"] == "dangling-conjunction" for f in findings), (text, findings)

    # Variantes de título de admonition do MkDocs, incluindo várias classes e sem espaço.
    for title in (
        "!!! note",
        "!!!note",
        "!!! info inline end \"Title\"",
        "!!! danger highlight blink \"Title\"",
        "??? note",
        "???+ note",
        '!!! note "Quoted title"',
    ):
        assert ADMONITION_TITLE.fullmatch(title), title
    for title in ("!!!+ note", "!!!+note"):
        assert not ADMONITION_TITLE.fullmatch(title), title

    # Títulos longos de admonition são cabeçalhos, não frases de prosa.
    long_title = '!!! note "' + " ".join(["title"] * 30) + '"'
    findings, _ = lint(long_title)
    assert not any(f["rule"] == "long-sentence" for f in findings), findings

    # Um título isolado não se junta à frase do corpo indentada com quatro espaços.
    body = " ".join(["word"] * 26) + "."
    findings, _ = lint('!!! note "Title"\n    ' + body)
    long_sentences = [
        f for f in findings if f["rule"] == "long-sentence"
    ]
    assert len(long_sentences) == 1, findings
    assert long_sentences[0]["match"] == "26 words", findings

    # Um título indentado com quatro espaços dentro de um item de lista também é isolado.
    list_title = '!!! info inline end "' + " ".join(["title"] * 30) + '"'
    findings, _ = lint("- item\n    " + list_title + "\n        " + body)
    long_sentences = [
        f for f in findings if f["rule"] == "long-sentence"
    ]
    assert len(long_sentences) == 1, findings
    assert long_sentences[0]["line"] == 3, findings
    assert long_sentences[0]["match"] == "26 words", findings

    # Um candidato a título longo, só com espaços, deve falhar rapidamente.
    assert not ADMONITION_TITLE.fullmatch("!!!" + " " * 32000)
    # Muitas palavras de classe seguidas de um título quebrado também devem falhar sem retrocesso.
    assert not ADMONITION_TITLE.fullmatch("!!! " + "info " * 16000 + '"')
    # ressalvas nunca são sinalizadas; "pode ter falhado" usa o infinitivo, que não é tempo composto
    findings, _ = lint("A requisição pode ter falhado. Pode ser um tempo limite. O disco pode ter enchido.")
    assert findings == [], findings
    # o particípio do tempo composto é masculino singular: "tem rodado", "tem definido", "temos começado"
    findings, _ = lint("A tarefa tem rodado. O job tem definido a flag. Temos começado.")
    assert sum(1 for f in findings if f["rule"] == "present-perfect") == 3, findings
    findings, _ = lint("A tarefa pode ter rodado.")
    assert not any(f["rule"] == "present-perfect" for f in findings), findings
    # perfeitos modais: o infinitivo "ter" não é auxiliar, com qualquer modal, negação ou espaço
    for modal in ("pode", "podem", "poderia", "deve", "devem", "precisa"):
        for gap in (" ", "  ", "\t", " não "):
            findings, _ = lint(f"A tarefa {modal}{gap}ter rodado.")
            assert not any(f["rule"] == "present-perfect" for f in findings), (modal, gap, findings)
    findings, _ = lint("A tarefa não pode ter rodado. A TAREFA PODE NÃO TER RODADO.")
    assert not any(f["rule"] == "present-perfect" for f in findings), findings
    findings, _ = lint("Ela pode já ter terminado. Ela pode nunca ter começado. Ela deveria ter parado.")
    assert not any(f["rule"] == "present-perfect" for f in findings), findings
    findings, _ = lint("Ela não poderia ter parado. Ela pode muito bem ter falhado. Ela não vai ter rodado.")
    assert not any(f["rule"] == "present-perfect" for f in findings), findings
    # um modal em um parágrafo anterior não protege o seguinte
    findings, _ = lint("Ela pode\n\ntem falhado.")
    assert sum(f["rule"] == "present-perfect" for f in findings) == 1, findings
    # o prefixo de citação e o marcador de lista são marcação: um modal no fim da linha anterior
    # ainda protege o infinitivo, também em uma citação e em uma lista
    for text in ("> Ela pode\n> ter falhado.", "> > Ela pode\n> > ter falhado.",
                 "Ela pode\nter falhado.", "- Ela pode\n  ter rodado.", "> - Ela pode\n>   ter rodado."):
        findings, _ = lint(text)
        assert not any(f["rule"] == "present-perfect" for f in findings), (text, findings)
    for text in ("> Ela pode\n>\n> tem falhado.", "> Ela pode\n>> tem falhado."):
        findings, _ = lint(text)
        perfect_lines = [f["line"] for f in findings if f["rule"] == "present-perfect"]
        assert perfect_lines == [text.count("\n") + 1], (text, findings)
    # uma frase que uma quebra de linha divide é encontrada uma vez, onde começa, também em uma
    # citação e em um item de lista; uma linha em branco, um item de lista ou um trecho de código a encerra
    for text, found in (("Depois damos\ninício ao servidor.", [("phrasal-verb", 1, 8)]),
                        ("Realizamos uma\ninstalação do sistema.", [("nominalization", 1, 1)]),
                        ("O job tem\nrodado duas vezes.", [("present-perfect", 1, 7)]),
                        ("O arquivo foi\nremovido pelo job.", [("passive-voice", 1, 11)]),
                        ("> Damos\n> início ao servidor.", [("phrasal-verb", 1, 3)]),
                        ("- Damos\n  início ao servidor.", [("phrasal-verb", 1, 3)]),
                        ("Damos início\nao servidor.", [("phrasal-verb", 1, 1)]),
                        ("O job pode ter\nrodado duas vezes.", []),
                        ("Damos\n\ninício ao servidor.", []),
                        ("Damos\n- início ao servidor.", []),
                        ("Execute `dar`\ninício ao servidor.", []),
                        ("| Damos |\n| início |", [])):
        findings, _ = lint(text)
        assert [(f["rule"], f["line"], f["col"]) for f in findings] == found, (text, findings)
    # um advérbio sem modal não é uma ressalva
    findings, _ = lint("A tarefa já tem rodado. Eles provavelmente tem terminado.")
    assert sum(f["rule"] == "present-perfect" for f in findings) == 2, findings
    findings, _ = lint("A tarefa tem rodado. Temos começado. A flag é definida.")
    assert sum(f["rule"] == "present-perfect" for f in findings) == 2, findings
    assert any(f["rule"] == "passive-voice" for f in findings), findings
    findings, _ = lint("A tarefa é rápida.")
    assert not any(f["rule"] == "passive-voice" for f in findings), findings
    # blocos de código ignorados
    findings, _ = lint("```\nx = a; y = b\n```")
    assert findings == []
    # uma cerca fecha somente com o mesmo caractere, com pelo menos o mesmo comprimento e nada depois
    for text in ("````md\n```\n````\n\nProse; here.",
                 "```\n~~~\n```\n\nProse; here.",
                 "~~~~\n~~~\n~~~~\n\nProse; here."):
        findings, _ = lint(text)
        assert [f["rule"] for f in findings] == ["semicolon"], (text, findings)
    findings, _ = lint("```\n```sh\nx = a; y = b\n```")
    assert findings == [], findings
    # uma cerca dentro de um bloco de citação é uma cerca
    findings, _ = lint("Text.\n\n> ```\n> x = a; y = b\n> ```\n\nProse; here.")
    assert [(f["rule"], f["line"]) for f in findings] == [("semicolon", 7)], findings
    # a regra de conjunção solta usa o mesmo estado de cerca
    findings, _ = lint("````md\n```\n- Do this e\n````")
    assert findings == [], findings
    findings, _ = lint("- Do this\n  ````md\n  ```\n  code e\n  ````\n- Do that")
    assert findings == [], findings
    # ela rastreia blocos HTML: ali nenhuma cerca abre e nenhum item de lista começa
    for text, lines in (("<div>\n```\n</div>\n\n- Open the valve e\n", [5]),
                        ("<!--\n```\n-->\n- Open the valve e\n", [4]),
                        ("<div>\n- Open the valve e\n</div>\n", []),
                        ("- x\n<div>\n- y e\n", []),
                        # um bloco HTML em um item, também na linha do marcador
                        ("- Open the valve\n\n  <div>\n  ```\n  </div>\n\n- Close it e\n", [7]),
                        ("- x\n  - y\n  <div>\n  ```\n  </div>\n\n- z e\n", [7]),
                        ("- <pre>\n  ```\n  </pre>\n- y e\n", [4]),
                        # uma linha com menos recuo encerra o item, e o bloco HTML nele
                        ("- x\n  <div>\n- y e\n", [3]),
                        ("- <pre>\n```\n- y e\n```\n", []),
                        ("- a\n  - b\n  <div>\n- c e\n", [4]),
                        # as linhas de um bloco <pre> ou de um comentário não são texto de item, e nenhum
                        # item começa ali; o GitHub oculta o texto após um comentário aberto
                        ("- Close it\n  <pre>\n  ```\n  - Step e\n- Next\n", []),
                        ("- a\n  <!--\n  x\n- b e\n", []),
                        ("- a\n  <?php\n  x e\n- b\n", []),
                        # um comentário aberto une os próximos itens até "-->"
                        ("- Run tests e\n  <!-- pending\n- Next:\n  <!-- closes -->\n  finish the checklist.\n", []),
                        ("- Run tests e\n  <!-- pending\n- Next\n", [1]),
                        # também a primeira linha desse bloco, quando ele permanece aberto
                        ("- Change summary:\n  <!-- Explain the change e\n  include test results.\n", []),
                        ("- <pre>Expected an expression after e\n  at parser.py:12\n", []),
                        ("- Fix it\n  <!-- old -->\n  <pre>a</pre> e\n", [3]),
                        # O GitHub mostra o texto de um bloco <script>: ele escapa a tag
                        ("- a\n  <script>\n  x e\n- b\n", [3]),
                        ("- a\n  <!--\n- b e\n\n<div>\n-->\n</div>\n\n- c e\n", [9]),
                        # em um item, o texto de um bloco <div> é texto do item: um marcador de lista
                        # ali inicia um item, como antes
                        ("- <div>\n  ```\n  - Step e\n- Next\n", [3]),
                        ("- a\n  - b\n  <div>\n  - c e\n  </div>\n", [4]),
                        ("  <!--\n  ```\n- Open it e\n", []),
                        # uma tag sozinha após uma linha de texto continua o parágrafo, então a
                        # cerca após ela abre
                        ("Text\n<span>\n```\n```\n- a e\n", [5]),
                        ("- x\n  <span>\n  ```\n  - y e\n  ```\n", []),
                        # um espaço sem quebra não é espaço em branco em uma tag
                        ("<div\u00a0class=\"note\">\n- Next e\n", [2]),
                        ("<br/>\u00a0\n- Next e\n", [2]),
                        # uma linha com espaço sem quebra é texto, também após "#"
                        ("#\u00a0Notes\n<img src=\"a.png\">\n- Run checks e\n", [3]),
                        ("Text\n\u00a0\n<img src=\"a.png\">\n- Run checks e\n", [4]),
                        # uma linha só com ">" encerra o parágrafo, e um cabeçalho em uma citação também
                        (">\n<img src=\"a.png\">\n- Run checks e\n", []),
                        ("> # Head\n<img src=\"a.png\">\n- Run checks e\n", []),
                        # uma tag sozinha interrompe um parágrafo de uma citação ou de um item que
                        # a linha não contém, como no cmark-gfm
                        ("> Note\n<img src=\"a.png\">\n- Run checks e\n", []),
                        ("- a\n<span>\n- b e\n", []),
                        ("- a\nlazy\n<span>\n- b e\n", []),
                        ("- a\n  - b\n  text\n  <span>\n  ```\n  ```\n- c e\n", [7]),
                        ("- a\n  - b\n\n  text\n  <span>\n  ```\n  ```\n- c e\n", [8]),
                        # "2." não pode interromper um parágrafo, então a linha da tag é texto de parágrafo
                        ("Text\n2. Example\n<br>\n- Open the valve e\n", [4]),
                        ("- a\n  Text\n  2. Example\n  <br>\n- Open the valve e\n", [5]),
                        ("Text\n1. Example\n<br>\n- Open the valve e\n", []),
                        ("Screenshot:\n2. <img src=\"example.png\">\n<br>\n- Run tests e\n", [4]),
                        ("Text\n2. # Heading\n<br>\n- Run tests e\n", [4]),
                        # um item vazio não pode interromper um parágrafo; um "-" vazio é um sublinhado setext
                        ("Text\n1. \n<br>\n- Run tests e\n", [4]),
                        ("Text\n* \n<br>\n- Run tests e\n", [4]),
                        ("Text\n- \n<br>\n- Run tests e\n", []),
                        # suas linhas são texto de parágrafo: nenhum bloco HTML começa nelas
                        ("Example:\n2. Steps\n   <details>\n   ```markdown\n- Run tests e\n   ```\n"
                         "   </details>\n", []),
                        ("Text\n2. Steps e\n   <details>\n", []),
                        ("Text\n2. Steps\n    <details>\n- Run tests e\n", [4]),
                        # um sublinhado setext encerra o parágrafo, então "2." inicia uma lista
                        ("Setup\n=====\n2. Install\n   - Linux\n   <div>Note</div>\n- Run tests e\n", [6]),
                        # um sublinhado preguiçoso é texto, e "<br>" após o item "2." é um bloco
                        ("- Setup\n=====\n2. Install\n<br>\n- Run tests e\n", []),
                        # um bloco HTML em um item continua após um marcador de lista nele
                        ("- <div>\n  ~~~\n  - Note\n  ~~~\n  </div>\n\n- Open the valve e\n", [7]),
                        ("-     code\n  <div>Note</div>\n- Open the valve e\n", [3]),
                        ("1. <details>\n   ~~~\n   - Linux\n   ~~~\n   </details>\n\n2. Run tests e\n", [7]),
                        ("- <div>\n  - Note\n\n  ~~~\n  - x e\n  ~~~\n- y e\n", [7]),
                        ("- <div>\n  ~~~\n  - Note\n    ~~~\n  </div>\n\n- Open the valve e\n", [7]),
                        # um bloco começa no recuo do item que contém a linha
                        ("- Example:\n  - Linux\n  <div>\n  ~~~\n  </div>\n\n    <div>\n    ~~~\n    </div>\n\n"
                         "- Run tests e\n", [11]),
                        # após o bloco, as linhas ficam no item que continha o bloco
                        ("- <div>\n  ~~~\n  - Note\n  </div>\n\n    <div>\n  ~~~\n    </div>\n\n- Run tests e\n",
                         [10]),
                        ("- <div>\n  ~~~\n  - Note\n\n    <div>\n  ~~~\n    </div>\n\n- Run tests e\n", [9]),
                        # um marcador de lista na linha que encerra o bloco é texto do bloco
                        ("- <textarea>\n  ~~~\n  - Note </textarea>\n\n    <div>\n  ~~~\n    </div>\n\n"
                         "- Run tests e\n", [9]),
                        ("- <pre>\n  ~~~\n  - Note </pre>\n\n    <div>\n  ~~~\n    </div>\n\n- Run tests e\n", [9]),
                        # após cinco ou mais espaços, ou em um item vazio, o conteúdo do item
                        # começa uma coluna após o marcador, então o bloco HTML fica no item
                        ("1.      code\n   <div>Note</div>\n2. Open the valve e\n", [3]),
                        ("-   \n  <div>Note</div>\n- Open the valve e\n", [3]),
                        ("-   \tcode\n  <div>Note</div>\n- Run tests e\n", [3]),
                        # uma tabulação após o marcador inicia um item que pode conter um bloco HTML
                        ("-\t# Heading\n  Text\n    <!--\n- Run tests e\n", [4]),
                        ("- # H\n  Text\n    <!--\n- Run tests e\n", []),
                        ("- Intro\n  Text\n    <!--\n- Run tests e\n", []),
                        ("-\t\tcode\n  <div>Note</div>\n- Run tests e\n", [3]),
                        ("-\t\n-\t\n  <div>\n- Run tests e\n", [4]),
                        # código indentado após o marcador não é parágrafo
                        ("  - \tcode\n  -->\n  <br>\n- Run tests e\n", [4]),
                        # um bloco HTML na linha de um marcador com tabulação fica nesse item
                        ("-\t<!--\n    <div>Example</div>\n    ~~~text\n\n    ~~~\n    -->\n- Run tests e\n", [7]),
                        ("- Parent\n  -\t<!--\n    <div>Example</div>\n    ~~~text\n\n    ~~~\n    -->\n- Run tests e\n", [8]),
                        ("- Parent\n  -\t<pre>\n    <div>Example</div>\n    ~~~text\n\n    ~~~\n    </pre>\n- Run tests e\n", [8]),
                        ("- Parent\n  -\t<!--\n    note\n    -->\n  Finish e\n", [5]),
                        ("- Parent\n  -\t<!--\n    ~~~\n    -->\n      <div>\n      ~~~\n      </div>\n- Run tests e\n", [8]),
                        ("- Parent\n  -\t<pre>\n    </pre>\n      <div>\n      ~~~\n      </div>\n- Run tests e\n", [7]),
                        ("- Parent\n  -\tExample\n    <!--\n    ~~~\n    -->\n      <div>\n      ~~~\n      </div>\n- Run tests e\n", [9]),
                        # uma cerca em linha de marcador contém código até seu fim ou o fim do item
                        ("- ~~~\n  <!--\n- Run tests e\n", [3]),
                        ("- ```html\n  <pre>\n  ```\n- Run tests e\n", [4]),
                        ("- Parent\n  -\t~~~\n    <!--\n- Run tests e\n", [4]),
                        ("- Parent\n  Text\n  -\t~~~\n      <!--\n- Run tests e\n", [5]),
                        # a linha que abre essa cerca não é texto de item, o item pode fechar
                        # e, depois dele, uma cerca em um item de lista termina junto com seu item
                        ("- ~~~ e\n  </div>\nText e\n", []),
                        ("- ~~~\n  ~~~\n  - Note e\n", [3]),
                        ("- ```\n  code\n  ```\n\n  ```\n  more\n\n- Run tests e\n", [8]),
                        ("-\t~~~\n    code\n    ~~~\n    ~~~\n    more\n- Run tests e\n", [6]),
                        ("- Parent\n  -\t~~~\n      code\n      ~~~\n  ~~~\n  more\n- Run tests e\n", [7]),
                        # uma tabulação no intervalo vai até a próxima parada, também para essa cerca
                        ("- \t~~~\n  - Run tests e\n", [2]),
                        ("- \t\t~~~\n  - Run tests e\n", [2]),
                        # código indentado após o marcador não é texto de item
                        ("-     Step e\n- Run tests\n", []),
                        # um item vazio contém suas linhas a partir de uma coluna após o marcador,
                        # e uma tabulação no intervalo vai até a próxima parada, também para uma cerca posterior
                        ("- ```\n  ```\n\n-   \n    ~~~\n  - Run tests e\n  ~~~\n", []),
                        ("- ~~~\n  ~~~\n\n- \tStep\n    ~~~\n  - Run tests e\n", [6]),
                        ("- ```\n  ```\n\n- \tcode\n   ~~~\n- Run tests e\n", []),
                        # um item vazio termina em uma linha em branco após seu marcador, também após uma tabulação
                        ("-   \n\n  <div>\n- Run tests e\n", []),
                        ("-\t\n\n  <div>\n- Run tests e\n", []),
                        # em um bloco HTML, e em um parágrafo de um item, o corpo de um
                        # marcador após cinco ou mais colunas é texto
                        ("- <div>\n  -     Run tests e\n  </div>\n", [2]),
                        ("- Text\n  2.     Step e\n", [2]),
                        # um item "-" vazio após um parágrafo é um sublinhado setext
                        ("Heading\n-   \n  <div>\n- Run tests e\n", []),
                        ("Heading\n-  \t\n  <div>\n- Run tests e\n", []),
                        # após código indentado com tabulação no intervalo, uma linha com quatro ou mais
                        # colunas a mais que uma coluna após o marcador é código, não HTML
                        ("-   \tcode\n      <custom>\n    ~~~\n  - Run tests e\n    ~~~\n", []),
                        ("-   \tcode\n      <!--\n- Run tests e\n", [3]),
                        # em outros casos, o item inicia um bloco HTML a partir de seu recuo de conteúdo,
                        # também após uma cerca na linha do marcador e após um bloco terminar
                        ("- \t~~~\n    ~~~\n      <!--\n    ~~~\n      -->\n    ~~~\n"
                         "    command e\n    ~~~\n", []),
                        ("- <div>\n  ~~~\n  - Note</div>\n\n  <!--\n  ~~~\n  -->\n- Run tests e\n",
                         [8]),
                        # um item aninhado vazio com tabulação ou sem nada após o marcador,
                        # e um item aninhado com código indentado após uma tabulação, contêm uma cerca a partir
                        # de uma coluna após o marcador, então a cerca termina junto com o item
                        ("- ~~~\n  ~~~\n  -\t\n    ~~~\n  - Run tests e\n", [5]),
                        ("- ~~~\n  ~~~\n  -\t\tcode\n    ~~~\n  - Run tests e\n", [5]),
                        ("- ~~~\n  ~~~\n  1.\n     ~~~\n  - Run tests e\n", [5]),
                        ("- ~~~\n  ~~~\n  -\n  -\n    ~~~\n  - Run tests e\n", [6]),
                        # um item vazio termina em uma linha em branco, e não pode interromper um
                        # parágrafo: a cerca fica no item externo
                        ("- ~~~\n  ~~~\n  -\t\n\n    ~~~\n  - Run tests e\n", []),
                        ("- ~~~\n  ~~~\n  text\n  *\n    ~~~\n  - Run tests e\n", []),
                        # após um item aninhado, também após uma linha preguiçosa de seu parágrafo, o
                        # item não tem parágrafo próprio, então um item vazio começa ali
                        ("- ~~~\n  ~~~\n  -\tStep\n  -\n    ~~~\n  - Run tests e\n", [6]),
                        ("- ~~~\n  ~~~\n  -\tStep\n  more\n  -\n    ~~~\n  - Run tests e\n", [7]),
                        ("- ~~~\n  ~~~\n  -\t\tcode\n      more\n  -\n    ~~~\n  - Run tests e\n",
                         [7]),
                        # texto após código indentado é um parágrafo do item externo
                        ("- ~~~\n  ~~~\n  -\t\tcode\n  text\n  -\n    ~~~\n  - Run tests e\n",
                         []),
                        # um item vazio sem nada após o marcador também contém a cerca
                        ("- ~~~\n  ~~~\n-\n  ~~~\n- Run tests e\n", [5]),
                        ("- ~~~\n  ~~~\n*\n  ~~~\n- Run tests e\n", [5]),
                        # "<br>" após um item inicia um bloco HTML fora da lista
                        ("-\tText\n<br>\n- Run tests e\n", [])):
        findings, _ = lint(text)
        assert [f["line"] for f in findings if f["rule"] == "dangling-conjunction"] == lines, (text, findings)
    # uma cerca citada termina com sua citação, e um ">" mais profundo em uma cerca é código
    for text, lines in (("> ```\n> code\n\nProse; here.", [4]),
                        ("```\n> ```\nx; y\n```\n\nProse; here.", [6]),
                        (">  > ```\n>  > x; y\n>  > ```\n\nProse; here.", [5]),
                        ("> ```\n>     ```\n> x; y\n> ```\n\nProse; here.", [6]),
                        ("```foo`bar\nProse; here.", [2]),
                        ("```\nx; y\n```` \t\n\nProse; here.", [5])):
        findings, _ = lint(text)
        assert [f["line"] for f in findings if f["rule"] == "semicolon"] == lines, (text, findings)
    # o fim de uma cerca citada em um item de lista não une a próxima linha ao item
    findings, _ = lint("- Item\n  > ```\n  > code\nProse e")
    assert findings == [], findings
    # uma tabulação é recuo até a próxima parada de 4, a partir de sua coluna real, também após ">"
    # um parágrafo de volta ao item pai, ou após uma citação no item, é prosa
    findings, _ = lint("- Step one\n    - detail\n\n    Back in step one.\n\n    Another; paragraph.\n")
    assert [(f["rule"], f["line"]) for f in findings] == [("semicolon", 6)], findings
    findings, _ = lint("- Item\n\n  > quote\n\n    More; text.\n")
    assert [(f["rule"], f["line"]) for f in findings] == [("semicolon", 5)], findings
    # uma crase em uma linha de tabela é texto, e uma crase escapada não abre trecho
    for text in ("Press the ` key; it opens.\n| a | b ` c |\n|---|---|\n",
                 "Type \\` to quote; it opens.\nThen run `x` now.\n",
                 "Mail <a`b@x.io> now; then `wait.\n"):
        findings, _ = lint(text)
        assert [(f["rule"], f["line"]) for f in findings] == [("semicolon", 1)], (text, findings)
    # um trecho aberto termina em uma crase escapada e em uma crase em um
    # autolink posterior: uma barra invertida e um "<" em um trecho de código são texto (#79)
    for text in ("A ` mark; here.\nSee <https://x.io/`a>.\n",
                 "Run `a;\nb\\` now.\n",
                 "Use `a; b\n<https://x.io/`c> now.\n"):
        findings, _ = lint(text)
        assert not any(f["rule"] == "semicolon" for f in findings), (text, findings)
    # um item irmão com marcador mais largo não é item filho (#79)
    for text in ("9. nine\n10. ten\n\n   Back text.\n\n    code; here\n",
                 "99. nine\n100. ten\n\n    Back text.\n\n     code; here\n"):
        findings, _ = lint(text)
        assert not any(f["rule"] == "semicolon" for f in findings), (text, findings)
    # um marcador ordenado diferente de 1 não interrompe um parágrafo, então nenhuma cerca abre (#79)
    for text in ("Text here\n2. ```\nnext; line\n\nMore; text.\n",
                 "Text here\n2) ~~~\nnext; line\n\nMore; text.\n"):
        findings, _ = lint(text)
        assert [(f["rule"], f["line"]) for f in findings] == [("semicolon", 3), ("semicolon", 5)], (text, findings)
    # uma cerca em um item de lista termina onde o item termina (#74)
    for text, lines_ in (("- ```\n  code\n- next; item\n\nProse; here.\n", [3, 5]),
                         ("- item\n\n  ```\n  code\n- next; item\n\nProse; here.\n", [5, 7]),
                         ("1. ```\n   a; b\n   ```\n\nProse; here.\n", [5]),
                         # o texto após a cerca está no item, não é código indentado
                         ("10. ```\n    code\n    ```\n    after; y\n", [4]),
                         # uma linha de cerca quatro colunas dentro de um parágrafo é texto, talvez fim de trecho
                         ("Text here\n2. ```\n    code\n    ```\nMore; text.\n\nAnd; later.\n", [5, 7]),
                         ("- outer\n  10. ```\n      code\n      ```\n    mid; z\n", [5]),
                         # uma linha que sai do item pode ser código indentado
                         ("01.  ```\n    code; here\n", []),
                         ("01.  x\n\n    code; here\n", []),
                         ("> 01.  ```\n>     code; here\n> - next; item\n", [3]),
                         # mais de quatro espaços após o marcador: a primeira linha é código indentado
                         ("-     ```\n       code; here\n     ```\n     after; y\n", []),
                         ("-     ```\n  code; a\n- next; b\n", [2, 3]),
                         # um item interrompe o parágrafo, e sua cerca contém a linha mais profunda
                         ("word\n  - ~~~\n    - Text; here.\n", []),
                         # a citação que contém o item termina, então o item também termina
                         ("> - ~~~\n    a; b\n", []),
                         # uma cerca após a citação que continha a lista fica no nível superior
                         ("> - Text; here.\n   ~~~\n> a; b\na; b\n", [1]),
                         # uma linha de citação mais profunda não é linha preguiçosa, então encerra a lista
                         ("- Text; here.\n> `\n  ~~~\n2. `x;`\n", [1]),
                         # uma linha de cerca quatro colunas além do conteúdo do item é código indentado
                         ("-     x\n      ```\n  y;\n  still;\n", [3, 4]),
                         ("- foo\n\n      ```\n  e;\n", [4])):
        findings, _ = lint(text)
        assert [(f["rule"], f["line"]) for f in findings] == [("semicolon", n) for n in lines_], (text, findings)
    # um nome de arquivo com extensão em maiúsculas, ou com nome de verbo, não é verbo (#79)
    findings, _ = lint("Confira a figura. Depois execute Verificar.PY e verificar-geometria.py agora.\n")
    assert not any(f["rule"] == "synonym-rotation" for f in findings), findings
    # um trecho real ainda oculta o ponto e vírgula na linha seguinte
    findings, _ = lint("Veja `the\ncode; here`\n")
    assert not any(f["rule"] == "semicolon" for f in findings), findings
    # uma cerca na linha de um marcador de lista é código, então a prosa após ela é lida
    for text, line in (("- ```python\n  a; b\n  ```\n\nProse; here.", 5),
                       ("1. ~~~\n   a; b\n   ~~~\n\nProse; here.", 5),
                       # dois espaços ficam à esquerda do conteúdo de "1.": o item e sua cerca terminam
                       # ali, e o próximo "~~~" abre uma cerca no nível superior (como no GitHub)
                       ("1. ~~~\n  a; b\n  ~~~\n\nProse; here.", 2),
                       ("> - ```python\n>   a; b\n>   ```\n\n> Prose; here.", 5)):
        findings, _ = lint(text)
        assert [(f["rule"], f["line"]) for f in findings] == [("semicolon", line)], (text, findings)
    findings, _ = lint("- see ```this; code\n")
    assert [f["rule"] for f in findings] == ["semicolon"], findings
    for text, line in (("\t```\n\tx = 1\n\t```\n\nProse; here.", 5),
                       ("```\nx\n\t```\ny; z\n```\n\nProse; here.", 7),
                       ("> ```\n> x\n>\t```\n> Use a; b.", 4),
                       ("> ```\n> x\n>  \t```\n> Use a; b.", 4),
                       (">\t> ```\n>\t> x; y\n>\t> ```\n\nProse; here.", 5),
                       ("- Item\n  ```\n\t```\n\nProse; here.", 5)):
        findings, _ = lint(text)
        assert [(f["rule"], f["line"]) for f in findings] == [("semicolon", line)], (text, findings)
    # uma cerca indentada com tabulação permanece em seu item de lista
    findings, _ = lint("- Run the build e\n\t```\n\tmake\n\t```\n  check the log.")
    assert findings == [], findings
    # uma linha com ">" em um bloco HTML é texto, não uma cerca citada. Uma linha em branco encerra um
    # bloco que começa com uma tag, e uma cerca citada depois dele é uma cerca.
    for text, lines in (("<div>\n> ```\n> Prose; here.\n> ```\n</div>", [3]),
                        ("<custom>\n> ```\n> Prose; here.\n> ```\n</custom>", [3]),
                        ("<!--\n> ```\n> Prose; here.\n> ```\n-->", [3]),
                        ("<div>\n\n> ```\n> x; y\n> ```\n\nProse; here.", [7]),
                        ("<details>\n\n> ```\n> a; b\n> ```\n\n</details>\n\nProse; here.", [9]),
                        ("<pre>\n> ```\n> Prose; here.\n> ```\n</pre>", [3]),
                        ("<?php\n> ```\n> Prose; here.\n> ```\n?>", [3]),
                        ("<![CDATA[\n> ```\n> Prose; here.\n> ```\n]]>", [3]),
                        # HTML inline não é bloco HTML: a cerca citada após ele é uma cerca
                        ("<span>Label</span>\n> ```\n> a; b\n> ```", []),
                        ("<kbd>Enter</kbd> starts the job.\n> ```\n> a; b\n> ```", []),
                        ("Text.\n<custom>\n> ```\n> a; b\n> ```", []),
                        # uma tag do tipo 7 após um cabeçalho ou uma cerca inicia um bloco
                        ("# Title\n<custom>\n> ```\n> Prose; here.\n> ```\n</custom>", [4]),
                        ("```\nx\n```\n<img src=\"a.png\">\n> ```\n> Prose; here.\n> ```", [6]),
                        # valores de atributo podem conter "<" e ">", um atributo inválido não é tag
                        ('<span title="a > b">\n> ```\n> Prose; here.\n> ```', [3]),
                        ("<custom a=>\n> ```\n> a; b\n> ```", []),
                        # um sublinhado setext, uma linha de citação vazia e uma quebra temática de um
                        # caractere encerram um parágrafo, então uma tag do tipo 7 após eles inicia um bloco
                        ("Title\n=====\n<custom>\n> ```\n> Prose; here.\n> ```\n</custom>", [5]),
                        ("> Quote.\n>\n<custom>\n> ```\n> Prose; here.\n> ```\n</custom>", [5]),
                        ("-*-\n<custom>\n> ```\n> a; b\n> ```", []),
                        ("Title\n-\n<custom>\n> ```\n> Prose; here.\n> ```\n</custom>", [5]),
                        ("> Quote.\n> >\n<custom>\n> ```\n> Prose; here.\n> ```\n</custom>", [5]),
                        # um sublinhado sem parágrafo, ou como linha preguiçosa, é texto
                        ("Intro.\n\n==\n<custom>\n> ```\n> a; b\n> ```", []),
                        ("> Title\n===\n<custom>\n> ```\n> a; b\n> ```", []),
                        ("> > Title\n> lazy\n> ===\n<custom>\n> ```\n> a; b\n> ```", []),
                        # um cabeçalho ou uma quebra temática citados não são linha de parágrafo
                        ("> # Note\n> ===\n<custom>\n> ```\n> a; b\n> ```", []),
                        ("> Note\n> ***\n<custom>\n> ```\n> Prose; here.\n> ```\n</custom>", [5]),
                        # a linha que encerra uma cerca citada pode iniciar um bloco HTML
                        ("> ```\n> x\n<custom>\n> ```\n> Prose; here.", [5]),
                        # um nome do tipo 1 não é tag do tipo 7
                        ("<pre/>\n> ```\n> a; b\n> ```", []),
                        ("</pre>\n> ```\n> a; b\n> ```", []),
                        ("<pre-x>\n> ```\n> Prose; here.\n> ```", [3]),
                        # nenhuma cerca abre em um bloco HTML, também sem ">"
                        ("<pre>\n```\nsample\n</pre>\n\nThe paragraph is here; it must be checked.", [6]),
                        ("<div>\n```\n\nProse; here.", [4]),
                        ("<DIV class=x>text\n> ```\n> Prose; here.\n> ```", [3])):
        findings, _ = lint(text)
        assert [f["line"] for f in findings if f["rule"] == "semicolon"] == lines, (text, findings)
    # uma cerca na coluna 0 encerra um item de lista
    findings, _ = lint("- Do this e\n```\nx\n```\n  done")
    assert [(f["rule"], f["line"]) for f in findings] == [("dangling-conjunction", 1)], findings
    # uma cerca citada também termina em uma linha com menos níveis de citação que não esteja em branco
    for text, line in (("> ```\n> x\nProse; here.", 3), ("> > ```\n> x; y", 2)):
        findings, _ = lint(text)
        assert [(f["rule"], f["line"]) for f in findings] == [("semicolon", line)], (text, findings)
    # uma cerca de fechamento até três colunas mais profunda que a de abertura a fecha
    findings, _ = lint("```\nx; y\n   ```\n\nProse; here.")
    assert [(f["rule"], f["line"]) for f in findings] == [("semicolon", 5)], findings
    # uma cerca de til abre com uma crase em sua string de informação
    findings, _ = lint("~~~ a`b\nx; y\n~~~\n\nProse; here.")
    assert [(f["rule"], f["line"]) for f in findings] == [("semicolon", 5)], findings
    # um marcador de alerta após uma cerca na mesma citação é texto, como o GitHub mostra
    body = " ".join(["word"] * 25) + "."
    findings, _ = lint(f"> ```\n> x\n> ```\n> [!NOTE]\n> {body}")
    assert [f["rule"] for f in findings] == ["long-sentence"], findings
    # uma cerca citada após um item de lista não se junta ao item
    findings, _ = lint("- Faça isto e\n\n> ```\n> code\n> ```\n  pronto")
    assert [f["rule"] for f in findings] == ["dangling-conjunction"], findings
    # todos os marcadores de lista suportados, variantes de maiúsculas e espaços finais
    findings, _ = lint(
        "- Confirme o alvo e\n"
        "* Registre o resultado OU  \n"
        "+ Feche o painel\n"
        "1. Inicie a tarefa e\n"
        "2) Pare a tarefa OU"
    )
    dangling = [f for f in findings if f["rule"] == "dangling-conjunction"]
    assert len(dangling) == 4, dangling
    assert [f["line"] for f in dangling] == [1, 2, 4, 5], dangling
    assert [f["col"] for f in dangling] == [1, 1, 1, 1], dangling
    assert all(f["level"] == "advisory-free" for f in dangling), dangling

    # linhas de continuação válidas e código isolado de quatro espaços são ignorados
    findings, _ = lint("  - Confirme o alvo e\n    registre o resultado.")
    assert not any(f["rule"] == "dangling-conjunction" for f in findings)
    findings, _ = lint("- Confirme o alvo e\n\tregistre o resultado.")
    assert not any(f["rule"] == "dangling-conjunction" for f in findings), findings
    findings, _ = lint("- Confirme o alvo\n  e")
    dangling = [f for f in findings if f["rule"] == "dangling-conjunction"]
    assert len(dangling) == 1 and dangling[0]["line"] == 2, dangling
    assert dangling[0]["col"] == 3, dangling
    findings, _ = lint("    - código e")
    assert not any(f["rule"] == "dangling-conjunction" for f in findings)
    findings, _ = lint("> - Confirme o alvo e\n> - Registre o resultado ou")
    assert not any(f["rule"] == "dangling-conjunction" for f in findings)
    findings, _ = lint("- Faça isto e\n~~~\ncódigo e\n~~~")
    dangling = [f for f in findings if f["rule"] == "dangling-conjunction"]
    assert len(dangling) == 1 and dangling[0]["line"] == 1, dangling
    findings, _ = lint("```text\n- código e\n```")
    assert not any(f["rule"] == "dangling-conjunction" for f in findings)

    # marcadores de um e três espaços e largura de continuação ordenada
    findings, _ = lint(" - Inicie a tarefa e\n   registre o resultado.")
    assert not any(f["rule"] == "dangling-conjunction" for f in findings)
    findings, _ = lint("-  Inicie a tarefa e\n   registre o resultado.")
    assert not any(f["rule"] == "dangling-conjunction" for f in findings)
    findings, _ = lint("-\tInicie a tarefa e")
    assert not any(f["rule"] == "dangling-conjunction" for f in findings)
    findings, _ = lint("   - Inicie a tarefa e", filename="fixture.md")
    dangling = [f for f in findings if f["rule"] == "dangling-conjunction"]
    assert len(dangling) == 1 and dangling[0]["col"] == 4, dangling
    assert dangling[0]["file"] == "fixture.md"
    assert dangling[0]["match"].endswith("e")
    assert "Complete o item" in dangling[0]["message"]
    findings, _ = lint("100. Inicie a tarefa e\n  texto sem relação")
    dangling = [f for f in findings if f["rule"] == "dangling-conjunction"]
    assert len(dangling) == 1, dangling
    findings, _ = lint("- Inicie a tarefa e.\n- Pare a tarefa ou,")
    assert not any(f["rule"] == "dangling-conjunction" for f in findings)
    findings, _ = lint("- Inicie a tarefa e\n\n  registre o resultado.")
    assert not any(f["rule"] == "dangling-conjunction" for f in findings)
    findings, _ = lint("- Item pai e\n  - Item aninhado ou")
    dangling = [f for f in findings if f["rule"] == "dangling-conjunction"]
    assert [f["line"] for f in dangling] == [1, 2], dangling

    # prosa comum, código inline e código cercado são ignorados
    findings, _ = lint("O processo pode incluir etapas e")
    assert not any(f["rule"] == "dangling-conjunction" for f in findings)
    findings, _ = lint("- Use `e` como rótulo")
    assert not any(f["rule"] == "dangling-conjunction" for f in findings)
    findings, _ = lint("- Combine `esquerda` e `direita`")
    assert not any(f["rule"] == "dangling-conjunction" for f in findings), findings
    findings, _ = lint("~~~\n- código e\n~~~")
    assert not any(f["rule"] == "dangling-conjunction" for f in findings)
    findings, _ = lint(("palavra " * 30).strip() + ".")
    assert any(f["rule"] == "long-sentence" for f in findings)
    # A sintaxe de tabela Markdown é layout, não prosa. Cada célula continua verificável.
    short_cell = " ".join(f"term{number}" for number in range(1, 25)) + "."
    for table in (
            "| Label | Detail |\n"
            "| --- | --- |\n"
            f"| Clear | {short_cell} |",
            "Label | Detail\n"
            "--- | ---\n"
            f"Clear | {short_cell}"):
        findings, words_total = lint(table)
        assert not any(f["rule"] == "long-sentence" for f in findings), findings
        assert words_total == 27, words_total
    # O GFM também aceita separadores de um traço, uma coluna e linhas de corpo irregulares.
    short_row = " ".join(f"term{number}" for number in range(1, 9))
    for table in (
            "| Label | Detail |\n|-|-|\n" + f"| {short_row} | {short_row} |\n" * 5,
            "| Label |\n| --- |\n" + f"| {short_row} |\n" * 8,
            "| Label | Detail |\n| --- | --- |\n| x |\n"
            + f"| {short_row} | {short_row} | extra |\n" * 2):
        findings, _ = lint(table)
        assert not any(f["rule"] == "long-sentence" for f in findings), (table, findings)
    long_cell = " ".join(f"term{number}" for number in range(1, 27)) + "."
    findings, _ = lint(
        "| Label | Detail |\n"
        "| --- | --- |\n"
        f"| Clear | {long_cell} |"
    )
    long_sentences = [f for f in findings if f["rule"] == "long-sentence"]
    assert len(long_sentences) == 1, long_sentences
    assert long_sentences[0]["match"] == "26 words", long_sentences
    # rotação de sinônimos: segundo membro sinalizado, o primeiro citado como referência
    findings, _ = lint("Confira o arquivo de configuração. Depois verifique a saída. Verifique de novo.")
    rot = [f for f in findings if f["rule"] == "synonym-rotation"]
    assert len(rot) == 1 and "'verificar' e 'conferir'" in rot[0]["message"], rot
    # um único termo consistente: sem sinalização
    findings, _ = lint("Confira a config. Confira a saída.")
    assert not any(f["rule"] == "synonym-rotation" for f in findings)
    # um nome de arquivo solto não é verbo
    findings, _ = lint(
        "Confira a figura antes de exportá-la. Depois execute verificar-geometria.py no arquivo exportado.")
    assert not any(f["rule"] == "synonym-rotation" for f in findings), findings
    findings, _ = lint("Confira a figura. Depois verifique o arquivo exportado.")
    assert any(f["rule"] == "synonym-rotation" for f in findings), findings
    # referências de caractere e alvos de link são marcação, não prosa
    findings, _ = lint("Press Ctrl&nbsp;C to stop &rarr; &#8594; &#x2192; now. "
                       "See [the docs](https://x.io/a;b) ou <https://x.io/a;b>.")
    assert not any(f["rule"] == "semicolon" for f in findings), findings
    findings, _ = lint('See [a](https://x.io/a;b "Title") e [b](<a b;c>) e [c](a(b;c)).')
    assert not any(f["rule"] == "semicolon" for f in findings), findings
    # uma URL solta é um link no GitHub: seu ";" e suas palavras não são prosa, e um
    # ";" após ela é prosa, porque o GitHub o deixa fora do link
    for text, rules in (("See https://x.io/a;b for it.", []),
                        ("See www.x.io/a;b for it.", []),
                        ("See https://x.io/robust-tool now.", []),
                        ("See https://x.io/a; then go.", [("semicolon", 19)]),
                        ("---\ndescription: See https://x.io/a;b now.\n---\nText.", [])):
        findings, _ = lint(text)
        assert [(f["rule"], f["col"]) for f in findings] == rules, (text, findings)
    # uma referência que o GitHub não lê como tal, ou que renderiza ";", é prosa
    for text in ("We closed the Q&As; then we left.", "Use &unknownentity; here.",
                 "Read this&#59; then stop.", "Read this&#x3b; then stop.", "Read&semi; this."):
        findings, _ = lint(text)
        assert [f["rule"] for f in findings] == ["semicolon"], (text, findings)
    # texto entre parênteses que não é destino de link é prosa
    findings, _ = lint("Leia [isto](robusto; agora).")
    assert [f["rule"] for f in findings] == ["marketing-adjective", "semicolon"], findings
    for text in ("See [a](b;c d).", "See [a](b(c;d).", "See [a](<b;c).", "See [a](b;c \"t\" x)."):
        findings, _ = lint(text)
        assert [f["rule"] for f in findings] == ["semicolon"], (text, findings)
    # o link pode continuar nas próximas linhas do seu parágrafo, e precisa fechar ali
    for text, cols in (("See [docs](https://x.io/a;b\n).", []),
                       ("See [a](b;c \"multi\nline title\") now.", []),
                       ("See [a](b;c\n\"title\") now.", []),
                       ("See [a](b;c (paren\ntitle)) now.", []),
                       ("> See [docs](https://x.io/a;b\n> ).", []),
                       ("See [docs](a;b\n\n).", [(1, 13)]),
                       ("See [a](b;c\n\n\"title\") now.", [(1, 10)]),
                       ("See [a](b;c\nnext line) now.", [(1, 10)]),
                       ("See [a](b(c);d \"oops).", [(1, 13)]),
                       ("See [a](b(c);d \"oops).\n\nNext; para.", [(1, 13), (3, 5)]),
                       ("See [a](b;c (paren (no)) now.", [(1, 10)]),
                       # um bloco que interrompe o parágrafo encerra o link
                       ("See [a](b;c \"x\n- y\") z.", [(1, 10)]),
                       ("See [a](b;c \"x\n# y\") z.", [(1, 10)]),
                       ("See [a](b;c \"x\n===\") z.", []),
                       ("See [a](b;c \"x\n===\n\") z.", [(1, 10)]),
                       ("See [a](b;c\n> )", [(1, 10)]),
                       ("> See [a](b;c\n)", []),
                       ("See [a](b;c \"x\n2. y\") z.", []),
                       # uma crase em um destino é texto, e o que começa primeiro vence
                       ("See [a](https://x.io/a;b`c`tail).", []),
                       ("See [x](a`b;c) e `d` e; f.", [(1, 23)]),
                       ("Run `a [b](c;d` now.", []),
                       ("A `` [a](b;c `` d) e; f", [(1, 21)]),
                       ("| A | B |\n|-|-|\n| [a](b;c`d`e) | x |", []),
                       # uma linha preguiçosa continua o parágrafo citado do link
                       ("> First line\nSee [a](b;c\n> ) now.", []),
                       # uma crase em um título é texto; um trecho de código após o link é um trecho
                       ("See [a](b \"x`y\") e `z; w` now.", []),
                       # em uma célula de tabela o link começa primeiro, e um bloco HTML não tem links
                       ("| A | B |\n|-|-|\n| [a](b`c) d; e` f | x |", [(3, 13)]),
                       ("<div>\nSee [a](b;c) now.\n</div>", [(2, 10)]),
                       # um cabeçalho não continua na linha seguinte
                       ("# See [a](b;c\n) now.", [(1, 12)]),
                       # um título que continua na linha seguinte também contém suas crases ali
                       ("See [a](b \"x\ny`z\") e `w; v` q.", []),
                       ("> See [a](b \"x\n> y\n> `z\") e `w; v` q.", []),
                       ("See [a](b \"x\ny\") a; `b` c", [(2, 6)]),
                       # uma crase que nenhum trecho de código contém é texto, também após um link
                       ("See [a](b \"y`z\") ``c ` d`` text; last `.", [(1, 32)]),
                       ("See [a](b \"x\ny`z\") ``c ` d`` text; last `.", [(2, 21)]),
                       ("Run ```a; b```` now.", [(1, 9)]),
                       # "](" e um espaço não iniciam destino
                       ("]( ;)", [(1, 4)]),
                       ("]( `);`", []),
                       ("`[`]( ;)", [(1, 7)]),
                       ("<aa:;[]( )>", [(1, 5)]),
                       # uma crase escapada é texto, e o restante de sua sequência pode abrir um trecho
                       ("\\```;``", []),
                       ("\\```;```", [(1, 5)]),
                       ("> \\```;``", []),
                       ("| A |\n|-|\n| \\```;`` |", []),
                       # O GitHub não mostra título de link em texto algum, então não é prosa
                       ("[a](b \"`;`\")", []),
                       ("[a](b \"`\n`;`\")", []),
                       ("[a](b \"`;\")`", []),
                       ("See [a](b \"x; y\") now; stop.", [(1, 22)]),
                       ("See [a](b \"x\ny; z\nw\") now; stop.", [(3, 8)]),
                       # um "]" escapado não inicia link, e um autolink que começa primeiro contém suas crases
                       ("[label\\](url \"visible; prose\")", [(1, 22)]),
                       ("[a\\](b;c) d", [(1, 7)]),
                       ("<https://example.com/\\``> visible; prose `.", [(1, 34)]),
                       ("<https://x.io/`a> b; c `.", [(1, 20)]),
                       ("See <https://x.io/a`b> e `c; d` e.", []),
                       ("`a <https://x` b; c>", [(1, 17)]),
                       # "](" é um link somente após um "[" do seu parágrafo que nenhum "]" fechou
                       ("](b \";\")", [(1, 6)]),
                       ("](b;c) d", [(1, 4)]),
                       ("](b \"`;`\")", []),
                       ("\\[a](b \";\")", [(1, 9)]),
                       ("[a] ](b \";\")", [(1, 10)]),
                       ("[a](x) ](b \";\")", [(1, 13)]),
                       ("[a <b>](c \";\") d", []),
                       ("[a\n](b \";\")", []),
                       ("> [a\n> ](b \";\")", []),
                       ("- [a\n  ](b \";\")", []),
                       ("[a\n\n](b \";\")", [(3, 6)]),
                       # uma imagem pode estar em um link; um link dentro de um link é texto
                       ("[![x](y)](z \";\")", []),
                       ("![a [b](c) d](e \";\") f", []),
                       ("[a [b](c) d](e \";\") f", [(1, 17)]),
                       # sem destino, o texto citado é o destino: sem título
                       ("[]( \"\n;\")", [(2, 1)]),
                       # um autolink ou uma tag inline começa primeiro; um "<" escapado não inicia nenhum dos dois
                       ("\\<aa:`>;`", []),
                       ("<aa:[a](b> \";\")", [(1, 13)]),
                       ("<span title=\"`\"> text; `", [(1, 22)]),
                       ("<span title=\"\\``\"> text; `", [(1, 24)]),
                       ("<b title='`'>`c; d`", []),
                       # O GitHub não mostra atributo algum de uma tag
                       ("x <b a=\"`;`\">", []),
                       ("<a href=\"](x ';')\"> a; b", [(1, 22)]),
                       ("x <b a=\";<b a=\"</b> y", [(1, 9)]),
                       # O GitHub mostra como texto uma tag que seu tagfilter escapa
                       ("x <title a=\"x;y\"> b", [(1, 14)]),
                       # um comentário, uma instrução de processamento, uma declaração e CDATA contêm seus colchetes
                       ("[a <!-- ] --> b](c \"d;\")", []),
                       ("[x <!-- [a](b) --> y](c \"d;\")", []),
                       ("[a <? ] ?> b](c \"d;\")", []),
                       ("[a <!X ] > b](c \"d;\")", []),
                       ("[a <![CDATA[ ] ]]> b](c \"d;\")", []),
                       ("x <!-- <a b=\" --> c; <d e=\"> f", [(1, 20)]),
                       ("x <!-- ](a;b) --> y", []),
                       ("x <? a; b ?> y", []),
                       ("x <? a> b; c ?> d", [(1, 10)]),
                       ("x <![CDATA[ a> b; c ]]> d", [(1, 17)])):
        findings, _ = lint(text)
        assert [(f["line"], f["col"]) for f in findings if f["rule"] == "semicolon"] == cols, (text, findings)
    findings, _ = lint("Press [stop](https://x.io); then wait. Use & ; here.")
    assert [f["col"] for f in findings if f["rule"] == "semicolon"] == [27, 46], findings
    # um bloco de código indentado é código, também em uma citação e sob um item de lista
    def semicolon_lines(text):
        return [f["line"] for f in lint(text)[0] if f["rule"] == "semicolon"]
    assert semicolon_lines("Intro text.\n\n    x = 1; y = 2\n\tz; w") == []
    assert semicolon_lines("> Intro.\n>\n>     x = 1; y = 2") == []
    assert semicolon_lines("- Item.\n\n      x = 1; y = 2") == []
    # não pode interromper um parágrafo, e o recuo próprio de um item de lista é prosa
    assert semicolon_lines("Intro text\n    goes on; here.") == [2]
    assert semicolon_lines("- Item.\n\n    More; text.") == [3]
    assert semicolon_lines("1. Item.\n\n   - Sub.\n\n     More; text.") == [5]
    # a lista termina em uma linha com menos recuo
    assert semicolon_lines("- Item.\n\nText.\n\n    x; y") == []
    # um item de lista que segue uma linha de texto, ou um item aninhado em uma lista apertada, ainda
    # define o recuo de conteúdo, então seu parágrafo de continuação indentado é prosa
    assert semicolon_lines("Steps to follow:\n- Open the file.\n\n    Then save it; close it.\n") == [4]
    assert semicolon_lines("- Open the file.\n  - Pick a row.\n\n      Then save it; close it.\n") == [4]
    assert semicolon_lines("- Item\ncontinued\n\n    More; text.") == [4]
    assert semicolon_lines("Intro text.\n\n    x = 1; y = 2\n") == []
    assert semicolon_lines("Steps:\n- Open the file.\n\n      x = 1; y = 2\n") == []
    # em um parágrafo, somente um marcador ou "1." com texto inicia uma lista, então seu recuo
    # não se aplica após "2." ou um marcador vazio
    assert semicolon_lines("Intro\n2. item\n\n    x = 1; y = 2") == []
    assert semicolon_lines("Intro\n*\n\n    x = 1; y = 2") == []
    assert semicolon_lines("Intro\n1. item\n\n    Then save it; close it.") == [4]
    # após uma citação, qualquer número inicia uma lista; uma quebra temática e um número de dez
    # dígitos não iniciam nenhuma, e um número muito longo não interrompe a sequência
    assert semicolon_lines("> Intro\n2. item\n\n    Then save it; close it.") == [4]
    assert semicolon_lines("Intro text.\n* * *\n    x = 1; y = 2") == []
    assert semicolon_lines("Text\n* * *\n\n    x = 1; y = 2") == []
    assert semicolon_lines("* * *\n  cont; `\n2. it; `") == [2]
    assert semicolon_lines("1234567890. item\n\n    x = 1; y = 2") == []
    assert semicolon_lines("Intro\n" + "1" * 5000 + ". digits; here.") == [2]
    # uma linha preguiçosa mantém o item aninhado aberto, então seu parágrafo após uma linha em branco é prosa
    assert semicolon_lines("- outer\n  - nested\n  outer again\n\n      Save it; close it.") == [5]
    # um trecho de código pode quebrar entre linhas de um mesmo parágrafo
    assert semicolon_lines("Run `a;\nb; c` now; then") == [2]
    assert semicolon_lines("Run ``a`;\nb;`` now.") == []
    # uma sequência que nada fecha no parágrafo é texto literal
    assert semicolon_lines("A ` mark; here.\n\nAnd ` there; too.") == [1, 3]
    # um trecho de código nunca cruza um limite de bloco: um novo item de lista, um cabeçalho,
    # uma cerca, uma linha só de citação, ou uma mudança de nível de citação
    assert semicolon_lines("- Press the ` key; it opens.\n- Run `x` now.\n") == [1]
    assert semicolon_lines("Press the ` key; it opens.\n# Run `x` now\n") == [1]
    assert semicolon_lines("Type ` to start; then stop.\n```\ncode\n```\nThe ` mark ends it.\n") == [1]
    assert semicolon_lines("> A ` mark; here.\n>\n> E ` there; too.\n") == [1, 3]
    assert semicolon_lines("# Title ` x\nText; with ` more\n") == [2]
    assert semicolon_lines("A ` mark; here.\n---\nAnd ` there; too.") == [1, 3]
    assert semicolon_lines("> A ` mark; here.\n> > E ` there; too.") == [1, 2]
    # um trecho ainda quebra dentro de um item de lista e de uma citação, também com sequência dupla
    assert semicolon_lines("Run `a;\nb` now.\n") == []
    assert semicolon_lines("- Run `a;\n  b` now.\n") == []
    assert semicolon_lines("> Run `a;\n> b` now.\n") == []
    assert semicolon_lines("Run ``a`;\nb;`` now.\n- Next `x;` y.") == []
    # uma linha encerra um trecho somente onde termina o parágrafo: "#" sem espaço é texto,
    # uma linha preguiçosa com menos ">" continua a citação, "2." não pode iniciar uma lista em um
    # parágrafo, e HTML inline é texto
    for text in ("A `foo;\n#bar`; done.", "> Run `code;\ncontinued` text; here.",
                 "Run `code;\n2. continued` text; here.",
                 "Run `code;\n#hashtag continued` text; here.",
                 "Run `code;\n<span>continued` text; here.",
                 "> > Run `code;\n> lazy\n> > continued` text; here."):
        assert semicolon_lines(text) == [text.count("\n") + 1], text
    # um próximo item da lista aberta, um sublinhado setext e um bloco HTML encerram o trecho
    assert semicolon_lines("1. Run `a;\n2. b` now; x") == [1, 2]
    assert semicolon_lines("Run `a;\n===\nb` now; x") == [1, 3]
    assert semicolon_lines("Run `a;\n<div>\n\nb` now; x") == [1, 4]
    assert semicolon_lines("Run `a;\n<div>\nb` now; x") == [1, 3]
    assert semicolon_lines("# Run `a;\nb` x;") == [1, 2]
    # um sublinhado preguiçoso, uma cerca ou um item que é código indentado, e uma tabulação após ">"
    assert semicolon_lines("> Run `a;\n===\nb` x;") == [3]
    assert semicolon_lines("- Run `a;\n===\nb` now; x") == [3]
    assert semicolon_lines("1. Press the ` key; it opens.\n===\nUse `x` here.") == []
    assert semicolon_lines("- item; `\n===\ntext; `") == [1]
    # uma quebra temática não é linha preguiçosa: encerra o item, então texto mais profundo após ela é código
    assert semicolon_lines("- Item; here.\n* * *\n    x = 1; y = 2") == [1]
    # o ``` indentado é texto de parágrafo, então o trecho termina em "b`" e "x;" é prosa (como no GitHub)
    assert semicolon_lines("Run `a;\n    ```\nb` x;") == [3]
    assert semicolon_lines("Run `a;\n    - b` x;") == [2]
    assert semicolon_lines("> Run `a;\n>\t- b` x;") == [1, 2]
    # qualquer item de lista após uma citação encerra a citação: não é linha preguiçosa
    assert semicolon_lines("> Press the ` key; it opens.\n2. Run `x` now; then stop.") == [1, 2]
    assert semicolon_lines("> Run `a;\n*\nb` x;") == [1, 3]
    assert semicolon_lines("> Quote text.\n- Press the ` key; it opens.\n> Run `x` now.") == [2]
    assert semicolon_lines("> > t w1; `\n> - q w2; `\n> > t w3; `") == [1, 2, 3]
    # cada parágrafo recebe seu próprio índice de sequência; um trecho em uma citação usa o nível de citação
    assert semicolon_lines("Run `a;\nb` x\n\nRun `c;\nd` y") == []
    assert semicolon_lines("> Run `a\n> b; c` now") == []
    # uma varredura do parágrafo encontra a última linha de cada tamanho de sequência
    assert _paragraph_runs(["x ` y", "a `` b ` c", "", "e ` f"], 0, 0, 0) == (2, {1: 1, 2: 1})
    assert _mask_code_spans("a ` b;", 0, lambda run: False) == ("a ` b;", 0)
    assert _mask_code_spans("a ` b;", 0, lambda run: run == 1) == ("a     ", 1)
    # rótulos por arquivo
    findings, _ = lint("a; b", filename="x.md")
    assert findings[0]["file"] == "x.md"
    # o código inline é mascarado, não apagado, para que as colunas correspondam à fonte
    findings, _ = lint("Execute `make all` e depois dê início ao nó.")
    phrasal = [f for f in findings if f["rule"] == "phrasal-verb"]
    assert len(phrasal) == 1 and phrasal[0]["col"] == 29, phrasal
    # uma frase termina após aspas e colchetes de fechamento
    twenty = " ".join(["word"] * 20)
    findings, _ = lint(f'He asked "{twenty}?" Then {twenty} ended. (It {twenty}.) Next.')
    assert not any(f["rule"] == "long-sentence" for f in findings), findings
    # abreviações não encerram uma frase
    findings, _ = lint(f"Use uma ferramenta, ex. a {twenty} linter aqui agora.")
    assert any(f["rule"] == "long-sentence" for f in findings), findings
    findings, _ = lint(f"Compare A vs. B in the {twenty} test.")
    assert any(f["rule"] == "long-sentence" for f in findings), findings
    # uma frase quebrada entre linhas é contada uma vez, em seu início
    findings, _ = lint(f"Intro text here.\nThe {twenty}\nwrapped tail words go here.")
    long_sentences = [f for f in findings if f["rule"] == "long-sentence"]
    assert len(long_sentences) == 1, long_sentences
    assert (long_sentences[0]["line"], long_sentences[0]["col"]) == (2, 1), long_sentences
    findings, _ = lint(f"- Item {twenty}\n  continued in the same item.")
    assert any(f["rule"] == "long-sentence" for f in findings), findings
    # o front matter inicial é ignorado, exceto sua description; os números de linha após ele continuam corretos
    findings, words_total = lint(f"---\nname: x\ndescription: {twenty} {twenty}.\n"
                                 "tags:\n  - a e\n---\nO job é robusto.")
    assert [(f["line"], f["rule"]) for f in findings] == [
        (3, "long-sentence"), (7, "marketing-adjective")], findings
    assert words_total == 44, words_total
    # a description é um parágrafo, em escalar citado, simples ou em bloco
    for text, expected in (
            ("---\nname: x\ndescription: Applies to `thor/` only; the rules are in a file.\n---\n\nText.\n",
             [(3, 37, "semicolon")]),
            ('---\ndescription: "Use it; then stop."\n---\n', [(2, 21, "semicolon")]),
            ("---\ndescription: >-\n    Use it\n    robusto; then stop.\nname: x\n---\n",
             [(4, 5, "marketing-adjective"), (4, 12, "semicolon")]),
            ("---\ndescription: Use `a\n  b; c` now; stop.\n---\n", [(3, 12, "semicolon")]),
            ("---\ndescription: ```\n---\n\nProse; here.\n", [(5, 6, "semicolon")]),
            ("---\n# note\nname: x\n---\n", []),
            ("---\nname: x\n# note; here\nsummary: a; b\n---\n", []),
            # um comentário antes da primeira chave, e um comentário após o valor
            ("---\n# metadata\nname: robust-tool\ndescription: Read the file.\n---\n", []),
            ("---\ndescription: Read the file. # robust; note\n---\n", []),
            ("---\ndescription: \"Read the file.\" # robust; note\n---\n", []),
            ("---\ndescription: Use it\n  # robust; note\n---\n", []),
            ("---\ndescription: \"Use it\n  across; lines\" # robust\n---\n", [(3, 9, "semicolon")]),
            # um título de link que continua nas próximas linhas da description
            ("---\ndescription: See [a](b \"x\n  y`z\") `w; v` q.\n---\n", []),
            ("---\ndescription: See [a](b \"x\n  y\n  z`w\") `p; q` r.\n---\n", []),
            ("---\ndescription: See [a](b \"x\n  y\") c; d.\n---\n", [(3, 8, "semicolon")]),
            ("---\ndescription: See [a](b \"x\n  y`z\") ``c ` d`` text; last `.\n---\n", [(3, 23, "semicolon")]),
            ("---\ndescription: ]( ;)\n---\n", [(2, 17, "semicolon")]),
            ("---\ndescription: See [a\n  ](b \";\") c; d.\n---\n", [(3, 13, "semicolon")]),
            ("---\ndescription: \\```;``\n---\n", []),
            # um "#" entre aspas, em um escalar em bloco ou dentro de uma palavra é texto
            ("---\ndescription: \"Read # the; file.\"\n---\n", [(2, 25, "semicolon")]),
            ("---\ndescription: 'It''s robusto' # c\n---\n", [(2, 21, "marketing-adjective")]),
            ("---\ndescription: >\n  a # robusto; b\n---\n", [(3, 7, "marketing-adjective"), (3, 14, "semicolon")]),
            ("---\ndescription: a#b; c\n---\n", [(2, 17, "semicolon")]),
            # a chave "description" entre aspas é a mesma chave
            ("---\n\"description\": robusto;\n---\n", [(2, 16, "marketing-adjective"), (2, 23, "semicolon")]),
            ("---\n'description' : a; b\n---\n", [(2, 18, "semicolon")]),
            ("---\n\"description\": |\n  a; b\n---\n", [(3, 4, "semicolon")]),
            ("---\n\"descriptions\": a; b\n---\n", []),
            # uma linha posterior que começa com a chave pode estar em um valor entre aspas de outra chave
            ("---\ndescription: robusto;\nexample: \"foo\ndescription: plain\"\n---\n",
             [(2, 14, "marketing-adjective"), (2, 21, "semicolon")]),
            # um comentário após um escalar em bloco tem menos recuo que seu texto
            ("---\ndescription: |\n    Use it.\n  # robust; note\n---\n", []),
            # chaves entre aspas, chaves com espaços e chaves com outros caracteres são YAML
            ("---\n\"robust-kit\": patch\n---\n", []),
            ("---\nallowed-tools: Bash; Read\n---\n", []),
            ("---\n$schema: robust; y\n---\n", []),
            ("---\nrésumé: a; b\n---\n", [])):
        findings, _ = lint(text)
        assert [(f["line"], f["col"], f["rule"]) for f in findings] == expected, (text, findings)
    # um bloco que não é YAML é Markdown: quebras temáticas em torno de prosa
    findings, _ = lint("---\n# Instructions\n\nStart; stop.\n\n- First.\n\n---\n")
    assert [(f["line"], f["rule"]) for f in findings] == [(4, "semicolon")], findings
    findings, _ = lint("---\nStart; stop.\n---\n")
    assert [(f["line"], f["rule"]) for f in findings] == [(2, "semicolon")], findings
    # uma chave simples com espaço é lida como prosa, como em "Step 1: run it"
    findings, _ = lint("---\nStep 1: run it; then: stop.\n---\n")
    assert [(f["line"], f["rule"]) for f in findings] == [(2, "semicolon")], findings
    # um bloco só de comentários é Markdown: um cabeçalho entre quebras temáticas
    findings, _ = lint("---\n# Note\n---\n\nText; here.\n")
    assert [(f["line"], f["rule"]) for f in findings] == [(5, "semicolon")], findings
    # um par --- posterior é uma quebra temática, não front matter
    findings, _ = lint(f"Intro.\n\n---\n{twenty} {twenty}.\n---")
    assert any(f["rule"] == "long-sentence" for f in findings), findings
    # linhas em branco, cabeçalhos, regras, itens de lista e citações encerram um bloco de prosa
    for sep in ("\n\n", "\n# Heading\n", "\n---\n", "\n- ", "\n> "):
        findings, _ = lint(f"First {twenty} line{sep}Second {twenty} line.")
        assert not any(f["rule"] == "long-sentence" for f in findings), (sep, findings)
    # um marcador de alerta do GitHub na primeira linha de uma citação não é palavra do corpo
    body = " ".join(["word"] * 25) + "."
    for alert in ("> [!NOTE]", "> [!tip]", ">[!Warning]", ">  [!CAUTION]  "):
        findings, _ = lint(f"{alert}\n> {body}")
        assert not any(f["rule"] == "long-sentence" for f in findings), (alert, findings)
    for text in (f"Text.\n\n> [!NOTE]\n> {body}", f"> Text.\n~~~\ncode\n~~~\n> [!NOTE]\n> {body}"):
        findings, _ = lint(text)
        assert not any(f["rule"] == "long-sentence" for f in findings), (text, findings)
    # Dentro de contêineres HTML o marcador é texto: marcador mais corpo somam 26 palavras.
    for opening, closing in (("<details>", "</details>"),
                             ('<DIV class="note">', "</DIV>"),
                             ("<section><details>", "</details></section>")):
        findings, _ = lint(f"{opening}\n\n> [!NOTE]\n> {body}\n\n{closing}")
        long_sentences = [f for f in findings if f["rule"] == "long-sentence"]
        assert [f["match"] for f in long_sentences] == ["26 words"], (opening, findings)
        findings, _ = lint(f"{opening}\n{closing}\n\n> [!NOTE]\n> {body}")
        assert not any(f["rule"] == "long-sentence" for f in findings), (opening, findings)
    findings, _ = lint(f"> [!NOTE]\n> {body}")
    assert not any(f["rule"] == "long-sentence" for f in findings), findings
    # Um fechamento interno ou uma tag de fechamento cercada não deve fechar o contêiner externo.
    for content in ("<details>\n<div>\n</div>",
                    "<details>\n\n~~~\n</details>\n~~~"):
        findings, _ = lint(f"{content}\n\n> [!NOTE]\n> {body}\n\n</details>")
        long_sentences = [f for f in findings if f["rule"] == "long-sentence"]
        assert [f["match"] for f in long_sentences] == ["26 words"], (content, findings)
    # Logo após <details>, ~~~ é texto HTML, não cerca. Então a linha </details> após
    # ela fecha o contêiner, e o alerta após ela fica fora, como o GitHub mostra.
    findings, _ = lint(f"<details>\n~~~\n</details>\n~~~\n\n> [!NOTE]\n> {body}\n\n</details>")
    assert not any(f["rule"] == "long-sentence" for f in findings), findings
    # Tags cercadas, comentadas, inline, vazias e autofechadas não abrem contêineres.
    for content in ("```html\n<details>\n```", "<!-- <details> -->",
                    "<span>Text.</span>", "<hr>", "<div />",
                    "<details></details>", "</details>"):
        findings, _ = lint(f"{content}\n\n> [!NOTE]\n> {body}")
        assert not any(f["rule"] == "long-sentence" for f in findings), (content, findings)
    # O GitHub mostra esses marcadores como texto, então continuam sendo palavras. O GitHub mostra as
    # duas últimas como alertas, mas nenhuma linha em branco ou cerca prova que uma citação começa.
    for text in (f"> [!FOO]\n> {body}", f"> [!NOTE] {body}", f"> Intro.\n> [!NOTE]\n> {body}",
                 f"> > [!NOTE]\n> > {body}", f"> Intro.\ncontinuation.\n> [!NOTE]\n> {body}",
                 f"- Item.\n\n  > [!NOTE]\n  > {body}",
                 f"Text.\n> [!NOTE]\n> {body}", f"   > [!NOTE]\n   > {body}"):
        findings, _ = lint(text)
        long_sentences = [f for f in findings if f["rule"] == "long-sentence"]
        assert [f["match"] for f in long_sentences] == ["26 words"], (text, long_sentences)
    # uma frase inicial em negrito ou itálico termina em seu marcador de ênfase de fechamento
    findings, _ = lint(f"**Lead.** The {twenty} more words here now.")
    assert not any(f["rule"] == "long-sentence" for f in findings), findings
    findings, _ = lint(f"_Note._ The {twenty} more words here now.")
    assert not any(f["rule"] == "long-sentence" for f in findings), findings
    findings, _ = lint(f"Veja **ex.** a {twenty} linter aqui agora.")
    assert any(f["rule"] == "long-sentence" for f in findings), findings
    # o marcador de fechamento encerra a frase também quando a sequência abre antes de um código
    # trecho, em uma frase anterior, ou após pontuação, quando sequências se aninham, quando a
    # regra do 3 pula uma sequência no meio, e após um marcador escapado; uma entidade ou
    # um comentário após ela não é sequência, e um "*" ou "_" em um link, um autolink ou uma tag
    # não abre nada; o GitHub não inicia link www ou http após um "[" aberto, após uma
    # citação, ou com "_" (também um "_" escapado) nas últimas partes do domínio; um
    # "~~" em código e um "~~~" de fechamento não geram tachado
    for lead in ("**`make test` passes.**", "**Step 2. Run the tests.**", "**Smith, J. R. (2021).**",
                 "~~**Old rule.**", "«**Rule.**", "Note:**Rule.**", "***Lead.***", "**Bold *lead.***",
                 "*Lead.*", "__Lead.__", "_A `code` lead._", "**2*3 a*b.**", "\\***Lead.**",
                 "**Ready.**&nbsp;", "**Ready.**<!-- done -->", "_Read <https://example.com/a_> first._",
                 "_See [the docs](https://a.b/_x_) first._", "_A <span title=\"a_b\">x</span> lead._",
                 "_Read <span data_>the guide</span> now._", "[See <?x > ] ?> https://example.com/*a now.*",
                 "See <?a > www.example.com/?>*draft now.*",
                 "_Mail <ci_bot_@example.com>._", "*See https://web.archive.org/web/*/x.com first.*",
                 "[See https://example.com/*a] now.*", "[See the\nhttps://example.com/*a] now.*",
                 "See \"www.example.com/*draft\" now.*", "Open www.my_site.com/*draft now.*",
                 "Open www.my\\_site.com/*draft now.*",
                 "~~*Old `~~` rule.*", "See ~~~*old~~~ now.*"):
        findings, _ = lint(f"{lead} The {twenty} more words here now.")
        assert not any(f["rule"] == "long-sentence" for f in findings), (lead, findings)
    # O GitHub lê a ênfase de um parágrafo como um todo: uma linha preguiçosa após uma
    # linha de citação e um marcador de lista que não inicia item estão no parágrafo,
    # e uma tag ou um comentário pode continuar na próxima linha; após um item de lista que
    # contém um bloco HTML, um cabeçalho ou uma citação, e após uma linha indentada
    # que o laço principal lê como fim da lista (uma linha de um item externo,
    # ou uma citação com recuo), o GitHub pode ler as linhas de outra forma
    # que o laço principal, então ali cada sequência conta como usada
    for lead in ("> *Read the\nguide here now.*", "*Read the\n2. guide here now.*",
                 "_Read <span\ntitle=\"a_\">the guide</span> now._", "_Read <span class=\"x\" title=\n\"a_\">the guide</span> now._",
                 "_Read the guide <!-- a\nb_ --> now._", "- <!-- note -->\n**Read the\n2. guide now.**",
                 "- <img src=\"x\">\n**Read the\n2. guide now.**", "- a\n    # b\n**Read the\n2. guide now.**",
                 "- a\n  <!DOCTYPE\nx> __Read the\nguide now.__", "- > *Read the\n  > guide here now.*",
                 "- a\n  > *see\n> b*Read the guide now.*", "- a *see\n    > b*Read the guide now.*",
                 "- a\n\n  > *see\n> b*Read the guide now.*", "> - a\n>\n>   > *see\n> > b*Read the guide now.*",
                 "- a\n  - b\n\n  *see\n    # c*Read the guide now.*",
                 "- a\n  - b\n\n  c\n\n  > *see\n> b*Read the guide now.*"):
        findings, _ = lint(f"{lead} The {twenty} more words here now.")
        assert not any(f["rule"] == "long-sentence" for f in findings), (lead, findings)
    # a description no front matter é um parágrafo, também para uma tag ou um
    # comentário que continua na próxima linha
    for lead in ("_Read <span\n  title=\"a_\">the guide</span> now._", "_Read the guide <!-- a\n  b_ --> now._"):
        findings, _ = lint(f"---\ndescription: |\n  {lead} The {twenty} more words here now.\n---\n")
        assert not any(f["rule"] == "long-sentence" for f in findings), (lead, findings)
    # uma sequência após a parada que abre ênfase também encerra a frase, e uma que
    # a fecha com um marcador sobrando
    for text in (f"It ran.*) The {twenty} more words* here now.",
                 f"*The {twenty} words end?** Then go on."):
        findings, _ = lint(text)
        assert not any(f["rule"] == "long-sentence" for f in findings), (text, findings)
    # um "*" ou "_" que a ênfase não usa não encerra frase: um glob, uma sequência fechada
    # sequência, uma palavra, um link, uma sequência após um link ou um tachado que fechou seu
    # abridor (um link deixa de fora um ")" sem "(", uma referência de caractere e o
    # "_" antes delas; um "[" escapado não interrompe um link; o GitHub não lê
    # domínio após seu primeiro caractere que não é ASCII), uma sequência
    # que o GitHub lê como não sequência (um "→" não é pontuação ali, e um "~" ao lado
    # de uma sequência é ignorado), e uma sequência após um fechador em que o GitHub para em um
    # fechador anterior que falhou
    for text in (f"The {twenty} words match file.* against the list.",
                 f"**Note:** the {twenty} words match file.* here.",
                 f"*Note* the {twenty} words match file.* here.",
                 f"\\*Note: the {twenty} words match file.* here.",
                 f"Read **.md files e {twenty} end.*) then go.",
                 f"«**`code` six.* e the {twenty} more words end.**",
                 f"{twenty} name snake_case e end._ then go on e on.",
                 f"{twenty} name __init__ e end.__ then go on e on.",
                 f"The {twenty} words <https://example.com/a_b>._ then go on e on.",
                 f"See <https://example.com/_notes> file._ then the {twenty} words go on.",
                 f"See [it](https://a.b/_x) file._ then the {twenty} words go on.",
                 f"See <span title=\"_a\">x</span> file._ then the {twenty} words go on.",
                 f"See <span _data>x</span> file._ then the {twenty} words go on.",
                 f"See <?a > _b ?> file._ then the {twenty} words go on.",
                 f"See <_build@example.com> file._ then the {twenty} words go on.",
                 f"See https://example.com/*.txt file.* then the {twenty} words go on.",
                 f"See www.example.com/_notes file._ then the {twenty} words go on.",
                 f"(See www.example.com/*a) file.* then the {twenty} words go on.",
                 f"_Read https://example.com/a_ first._ then the {twenty} words go on.",
                 f"~~*Old~~ rule.* then the {twenty} words go on.",
                 f"_See (https://example.com/a_) now._ then the {twenty} words go on.",
                 f"_See https://example.com/a_&amp; now._ then the {twenty} words go on.",
                 f"\\[See https://example.com/*a file.* then the {twenty} words go on.",
                 f"See https://éditions.my_site.fr/*a file.* then the {twenty} words go on.",
                 f"See →**(beta).** then the {twenty} words go on.",
                 f"Use ~~old~~**(new).** then the {twenty} words go on.",
                 f"__a._, b_, end._ then the {twenty} words go on."):
        findings, _ = lint(text)
        long_sentences = [f for f in findings if f["rule"] == "long-sentence"]
        assert len(long_sentences) == 1, (text, long_sentences)
    # um parágrafo termina em uma linha em branco, também em uma citação e após um item de lista
    # que contém um bloco HTML, e uma célula de tabela é um parágrafo, também a última
    # antes de uma linha que o GitHub lê como linha de tabela; uma tag no fim do
    # parágrafo, um "<" escapado, um "<" em um trecho de código, em um valor de atributo
    # ou no texto exibido de uma instrução de processamento não continuam em nenhuma linha, e uma
    # tag em texto indentado não é bloco HTML; uma lista em um bloco de citação, e uma linha
    # sem recuo após uma linha em branco, são lidos normalmente
    for text in (f"*See the\n\nlist now.* then the {twenty} words go on.",
                 f"> - See the {twenty} file.* then words go on.",
                 f"- a\n\n  > b\n\nSee the {twenty} file.* then words go on.",
                 f"- a\n  - b\n\n  c\n\n> See the {twenty} file.* then words go on.",
                 f"> *See the\n\nlist now.* then the {twenty} words go on.",
                 f"- <!-- note -->\n\nSee file.* then the {twenty} words go on.",
                 f"| a | b |\n| - | - |\n| *See the | list now.* then the {twenty} words go on. |",
                 f"| a | b |\n| - | - |\n| x | *See the |\nlist now.* then the {twenty} words go on.",
                 f"See the {twenty} file.* then words go on <span",
                 f"See the {twenty} file.* then \\<span\nwords go on.",
                 f"See the {twenty} file.* then `<!--`\nwords go on.",
                 f"See the {twenty} file.* <b title=\"<!--\">x</b> then\nwords go on.",
                 f"See the {twenty} file.* <?a > <!-- ?> then\nwords go on.",
                 f"- See the {twenty} file.* then\n      <div> words go on."):
        findings, _ = lint(text)
        long_sentences = [f for f in findings if f["rule"] == "long-sentence"]
        assert len(long_sentences) == 1, (text, long_sentences)
    # muitas sequências abertas e muitos fechadores que não encontram abridor continuam lineares
    findings, _ = lint("*a " * 30000 + "c_ " * 30000 + "end.*")
    assert [f["match"] for f in findings if f["rule"] == "long-sentence"] == ["60001 words"], findings
    # uma abreviação com pontos encerra uma frase antes de uma palavra com maiúscula
    findings, _ = lint(f"A equipe enviou em E.U.A. Depois {twenty} hoje.")
    assert not any(f["rule"] == "long-sentence" for f in findings), findings
    # itens de lista aninhados, itens de lista citados e linhas HTML encerram um bloco de prosa
    for text in (f"- First item\n    - First {twenty} line\n      - Second {twenty} line",
                 f"> - First {twenty} line\n> - Second {twenty} line",
                 f"<!-- First {twenty} line -->\nSecond {twenty} line.",
                 f"> First {twenty} line.\n>\n> Second {twenty} line."):
        findings, _ = lint(text)
        assert not any(f["rule"] == "long-sentence" for f in findings), (text, findings)
    # um prefixo de bloco de citação não é palavra em uma frase citada quebrada
    findings, _ = lint("> " + "\n> ".join(["word word word word word"] * 5) + ".")
    assert not any(f["rule"] == "long-sentence" for f in findings), findings
    # uma linha de continuação preguiçosa, sem ">", permanece na frase citada
    lazy_quote = ("The agent reads each line of the log file from the local disk "
                  "into a buffer e writes the words to the output in one order.")
    for text in ("> " + lazy_quote.replace(" disk ", " disk\n"),
                 "> " + lazy_quote.replace(" disk ", " disk\n> ")):
        findings, _ = lint(text)
        long_sentences = [f for f in findings if f["rule"] == "long-sentence"]
        assert [f["match"] for f in long_sentences] == ["26 words"], (text, findings)
    # um marcador de lista também não é palavra, em qualquer estilo de marcador
    twenty_five = " ".join(f"term{number}" for number in range(1, 26)) + "."
    for marker in ("-", "*", "+", "1.", "1)", "  -", "> -"):
        findings, _ = lint(f"{marker} {twenty_five}")
        assert not any(f["rule"] == "long-sentence" for f in findings), (marker, findings)
    findings, _ = lint(f"- term0 {twenty_five}")
    long_sentences = [f for f in findings if f["rule"] == "long-sentence"]
    assert [(f["match"], f["col"]) for f in long_sentences] == [("26 words", 3)], long_sentences
    # um trecho de código no início da linha não transforma o próximo token em marcador de lista
    findings, _ = lint(f"`label` 1) {twenty_five}")
    long_sentences = [f for f in findings if f["rule"] == "long-sentence"]
    assert [f["match"] for f in long_sentences] == ["26 words"], long_sentences
    # pontuação solta não é palavra: separadores de trecho de código e travessões com espaço
    for separator in (", ", " ", " / "):
        names = separator.join(f"`a{number}`" for number in range(30))
        findings, _ = lint(f"Os adaptadores são {names}.")
        assert not any(f["rule"] == "long-sentence" for f in findings), (separator, findings)
    findings, _ = lint(" ".join(f"term{number}" for number in range(1, 25)) + " — term25.")
    assert not any(f["rule"] == "long-sentence" for f in findings), findings
    findings, _ = lint(f"Use `make` — {twenty_five}")
    long_sentences = [f for f in findings if f["rule"] == "long-sentence"]
    assert [f["match"] for f in long_sentences] == ["26 words"], long_sentences
    # um bloco longo continua linear: uma frase curta por linha, sem linhas em branco
    findings, _ = lint("The agent read the log.\n" * 20000)
    assert not any(f["rule"] == "long-sentence" for f in findings)
    # uma linha longa com muitos trechos de código, e muitos links que continuam na próxima linha, continuam lineares
    findings, _ = lint("`x` " * 60000 + "c; d.")
    assert [(f["rule"], f["col"]) for f in findings] == [("semicolon", 240002)], findings
    findings, _ = lint("[a](x;y\n)\n" * 5000)
    assert not any(f["rule"] == "semicolon" for f in findings), findings
    # sinalizadores podem aparecer entre caminhos de arquivo
    with tempfile.TemporaryDirectory() as tmp:
        paths = [os.path.join(tmp, name) for name in ("a.md", "b.md")]
        for path in paths:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("Short line here.\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            assert main([paths[0], "--json", paths[1]]) == 0
        assert json.loads(out.getvalue())["words"] == 6, out.getvalue()
        # sinalizadores --disable repetidos se somam em vez de se substituírem
        with open(paths[0], "w", encoding="utf-8") as fh:
            fh.write("a; b. " + " ".join(["word"] * 30) + ".\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            assert main([paths[0], "--json", "--disable", "semicolon",
                         "--disable", "long-sentence"]) == 0
        assert json.loads(out.getvalue())["count"] == 0, out.getvalue()
        # um arquivo que não é UTF-8 válido é ilegível: sai com código 2, sem traceback
        bad_path = os.path.join(tmp, "bad.md")
        with open(bad_path, "wb") as fh:
            fh.write(b"Text \xff here.\n")
        err = io.StringIO()
        try:
            with contextlib.redirect_stderr(err):
                main([bad_path])
        except SystemExit as e:
            assert e.code == 2, e.code
        else:
            raise AssertionError("invalid utf-8")
        message = err.getvalue()
        assert "bad.md" in message and "Traceback" not in message, message
    # a análise da linha de comando rejeita erros de digitação e valores inválidos
    for bad in (["--basline", "3"], ["--baseline"], ["--baseline", "x"],
                ["--baseline", "-1"], ["--disable", "passive"], ["--base", "3"]):
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                main(bad)
        except SystemExit as e:
            assert e.code == 2, (bad, e.code)
        else:
            raise AssertionError(bad)
    assert _rule_list("passive-voice,present-perfect") == {"passive-voice", "present-perfect"}
    assert _rule_list("gerundismo") == {"gerundismo"}
    with tempfile.TemporaryDirectory() as tmp:
        gerund = os.path.join(tmp, "gerund.md")
        with open(gerund, "w", encoding="utf-8") as fh:
            fh.write("Vamos estar enviando o arquivo.\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            assert main([gerund, "--json"]) == 1
        assert [f["rule"] for f in json.loads(out.getvalue())["violations"]] == ["gerundismo"]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            assert main([gerund, "--json", "--disable", "gerundismo"]) == 0
        assert json.loads(out.getvalue())["count"] == 0, out.getvalue()
    # um bloco HTML em um bloco de citação contém texto, e termina com sua citação
    findings, _ = lint("> <div>\n> ```\n> This is prose; keep it.\n> ```\n> </div>")
    assert [(f["rule"], f["line"]) for f in findings] == [("semicolon", 3)], findings
    findings, _ = lint("> <div>\n\n```\nx; y\n```\n\nProse; here.")
    assert [(f["rule"], f["line"]) for f in findings] == [("semicolon", 7)], findings
    # uma linha com ">" em um bloco HTML aberto é seu texto, não o fim de uma citação
    findings, _ = lint("<div>\n> Note.\n>\n> ```\n> a; b\n> ```\n</div>")
    assert [(f["rule"], f["line"]) for f in findings] == [("semicolon", 5)], findings
    findings, _ = lint("<div>\n>\n```\nText; here.\n```")
    assert [(f["rule"], f["line"]) for f in findings] == [("semicolon", 4)], findings
    # uma citação após um parágrafo inicia um bloco de citação, então uma tag do tipo 7 nela inicia um bloco
    findings, _ = lint("Paragraph.\n> <widget>\n> ```\n> Text; here.\n> ```")
    assert [(f["rule"], f["line"]) for f in findings] == [("semicolon", 4)], findings
    print("selftest OK")


RULE_IDS = {rule_id for rule_id, *_ in RULES} | {
    "long-sentence", "synonym-rotation", "dangling-conjunction"}


def _rule_list(value):
    rules = {r for r in value.split(",") if r}
    unknown = rules - RULE_IDS
    if unknown:
        raise argparse.ArgumentTypeError(
            f"regra(s) desconhecida(s): {', '.join(sorted(unknown))}. "
            f"Regras conhecidas: {', '.join(sorted(RULE_IDS))}")
    return rules


def _non_negative_int(value):
    try:
        n = int(value)
    except ValueError:
        n = -1
    if n < 0:
        raise argparse.ArgumentTypeError(f"esperado um inteiro não negativo, recebido {value!r}")
    return n


def main(argv):
    # Texto em português tem acentos: no Windows, a entrada e a saída padrão usam a página de
    # código do console (cp1252) e corrompem "início" e "análise" antes que as regras os vejam.
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, ValueError):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        prog="ste-lint.py", allow_abbrev=False,
        description="Linter determinístico para as regras estruturais do STE. "
                    "Lê a entrada padrão quando nenhum FILE é informado.")
    parser.add_argument("paths", nargs="*", metavar="FILE")
    parser.add_argument("--json", action="store_true", help="exibe os achados em JSON")
    parser.add_argument("--baseline", type=_non_negative_int, default=0, metavar="N",
                        help="passa, a menos que as violações rígidas excedam N (padrão 0)")
    parser.add_argument("--disable", type=_rule_list, action="append", default=[],
                        metavar="RULES",
                        help="IDs de regras separados por vírgula para silenciar; pode ser repetido")
    parser.add_argument("--selftest", action="store_true", help="executa os testes internos")
    # a análise intercalada mantém os sinalizadores válidos entre caminhos de arquivo
    args = parser.parse_intermixed_args(argv)
    if args.selftest:
        selftest()
        return 0
    as_json, baseline, paths = args.json, args.baseline, args.paths
    disabled = set().union(*args.disable)

    findings, words_total = [], 0
    if paths:
        for p in paths:
            try:
                with open(p, encoding="utf-8") as fh:
                    text = fh.read()
            except OSError as e:
                parser.error(f"não foi possível ler {p}: {e.strerror}")
            except UnicodeDecodeError as e:
                # Um arquivo que não é UTF-8 válido é ilegível.
                parser.error(f"não foi possível ler {p}: {e}")
            f, w = lint(text, filename=p)
            findings.extend(f)
            words_total += w
    else:
        findings, words_total = lint(sys.stdin.read())

    findings = [f for f in findings if f["rule"] not in disabled]
    hard_count = sum(1 for f in findings if f["level"] == "advisory-free")
    report(findings, words_total, as_json, hard_count, baseline)
    return 1 if hard_count > baseline else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
