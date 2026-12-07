"""Glossario de termos pt-BR: nomes proprios, jargao e correcoes dirigidas.

Uso duplo (docs/05):
1. initial_prompt do Whisper, para enviesar o decoder — LIMITE RIGIDO de 224 tokens.
2. Correcao pos-hoc das regras "errado -> certo" sobre o texto final.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from ..models import Transcript

MAX_PROMPT_TOKENS = 224
# Aproximacao conservadora: em pt-BR o tokenizer do Whisper gasta ~2 tokens por palavra.
_TOKENS_PER_WORD = 2


@dataclass
class Glossary:
    terms: list[str] = field(default_factory=list)
    corrections: dict[str, str] = field(default_factory=dict)
    truncated: int = 0  # quantos termos ficaram de fora do prompt

    def as_prompt(self) -> str:
        """Monta o initial_prompt respeitando o limite de 224 tokens.

        Trunca e REGISTRA quantos ficaram de fora. Falhar em silencio aqui seria pior que
        nao ter glossario: o usuario acharia que os termos estao ativos.
        """
        if not self.terms:
            return ""
        budget = MAX_PROMPT_TOKENS - 8  # folga para a pontuacao da frase
        used = 0
        chosen: list[str] = []
        for term in self.terms:
            cost = max(1, len(term.split())) * _TOKENS_PER_WORD
            if used + cost > budget:
                break
            chosen.append(term)
            used += cost
        self.truncated = len(self.terms) - len(chosen)
        return "Termos: " + ", ".join(chosen) + "."

    def apply(self, transcript: Transcript) -> Transcript:
        """Aplica as regras 'errado -> certo' respeitando limites de palavra."""
        if not self.corrections:
            return transcript
        for seg in transcript.segments:
            seg.text = self.apply_to_text(seg.text)
            for i, w in enumerate(seg.words):
                fixed = self.apply_to_text(w.text)
                if fixed != w.text:
                    seg.words[i] = type(w)(
                        start=w.start, end=w.end, text=fixed, probability=w.probability
                    )
        return transcript

    def apply_to_text(self, text: str) -> str:
        for wrong, right in self.corrections.items():
            pattern = re.compile(rf"\b{re.escape(wrong)}\b", re.IGNORECASE)
            text = pattern.sub(right, text)
        return text


def load_glossary(path: Path | str | None) -> Glossary:
    if not path:
        return Glossary()
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"glossario nao encontrado: {p}")

    terms: list[str] = []
    corrections: dict[str, str] = {}
    for raw in p.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "->" in line:
            wrong, _, right = line.partition("->")
            wrong, right = wrong.strip(), right.strip()
            if wrong and right:
                corrections[wrong] = right
                terms.append(right)
        else:
            terms.append(line)

    seen: set[str] = set()
    unique = [t for t in terms if not (t.lower() in seen or seen.add(t.lower()))]
    return Glossary(terms=unique, corrections=corrections)
