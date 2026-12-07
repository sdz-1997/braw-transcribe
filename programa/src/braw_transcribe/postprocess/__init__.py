"""Pos-processamento: anti-alucinacao, glossario e quebra de legenda."""

from .glossary import Glossary, load_glossary
from .hallucination import filter_hallucinations
from .segment import split_for_subtitles

__all__ = [
    "Glossary",
    "load_glossary",
    "filter_hallucinations",
    "split_for_subtitles",
]
