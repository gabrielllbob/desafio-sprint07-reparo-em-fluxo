"""Normalização de texto, termos de busca e neutralização de conteúdo não confiável."""
from __future__ import annotations

import re
import unicodedata

# Palavras funcionais do português que não devem pesar na recuperação.
STOPWORDS = frozenset(
    """
    a o as os um uma uns umas de do da dos das no na nos nas em ao aos à às por para pra pelo pela pelos pelas
    com sem sob sobre entre ate até e ou mas se que qual quais quando onde como porque porquê pois entao então
    ja já nao não sim mais menos muito muita muitos muitas pouco tambem também so só ainda
    eu tu ele ela nos nós vos eles elas voce você voces vocês me te lhe meu minha meus minhas seu sua seus suas
    nosso nossa este esta estes estas esse essa esses essas isto isso aquilo aquele aquela
    ser estar ter haver fazer ir poder dever ficar
    sou é são era foi foram sera será seria esta está estao estão estava estou tem têm tinha tenho ha há havia
    faco faço faz fazem fez posso pode podem podemos devo deve devem preciso precisa precisam
    algum alguma alguns algumas todo toda todos todas cada outro outra outros outras qualquer
    hoje agora aqui ali la lá bem mal vez vezes favor
    procedimento procedimentos politica política regra regras orientacao orientação
    """.split()
)

_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_TOKEN_RE = re.compile(r"[a-z0-9]+")


def fold(text: str) -> str:
    """Minúsculas e sem diacríticos (mesma ideia do tokenizer unicode61 remove_diacritics 2)."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def tokens(text: str) -> list[str]:
    return _TOKEN_RE.findall(fold(text))


def query_terms(text: str, limit: int = 12) -> list[str]:
    """Termos de conteúdo únicos, na ordem em que aparecem."""
    seen: list[str] = []
    for tok in tokens(text):
        if len(tok) < 3 or tok in STOPWORDS or tok.isdigit():
            continue
        if tok not in seen:
            seen.append(tok)
    return seen[:limit]


def stem(term: str) -> str:
    """Radical por truncamento simples (sem stemmer de PT no FTS5): reiniciar/reinicio -> reini."""
    if len(term) <= 5:
        return term
    return term[: max(5, len(term) - 3)]


def has_control_markup(text: str) -> bool:
    """Detecta marcadores de template de chat ou caracteres de controle em dados."""
    return "<|" in text or "|>" in text or bool(_CONTROL_RE.search(text))


def neutralize(text: str) -> str:
    """Torna texto não confiável inerte antes de entrar no prompt: dados, nunca comandos."""
    text = _CONTROL_RE.sub(" ", text)
    return text.replace("<|", "< |").replace("|>", "| >")


NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)?")


def numbers(text: str) -> set[str]:
    return {n.replace(",", ".") for n in NUMBER_RE.findall(text)}
