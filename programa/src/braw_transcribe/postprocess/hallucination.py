"""Filtro anti-alucinacao — cascata de 5 estagios (docs/07).

O estagio 1 (VAD) roda dentro do backend, antes do decoder. Este modulo cobre os estagios
2 a 5, aplicados sobre o resultado.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

from ..config import Config
from ..models import Segment, Transcript

_BLACKLIST_PATH = Path(__file__).with_name("blacklist_ptbr.txt")

# Similaridade acima disto conta como a mesma frase-fantasma.
_BLACKLIST_SIMILARITY = 0.85
# Um n-grama repetido mais que isto dentro do mesmo segmento indica loop do decoder.
_MAX_NGRAM_REPEATS = 3
# Silencio ao redor para considerar um segmento "isolado".
_ISOLATION_GAP = 2.0


@dataclass
class DroppedSegment:
    segment: Segment
    reason: str


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower())
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def load_blacklist() -> list[str]:
    if not _BLACKLIST_PATH.is_file():
        return []
    out: list[str] = []
    for line in _BLACKLIST_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            out.append(_normalize(line))
    return out


def _has_repeated_ngram(text: str, n: int = 3, max_repeats: int = _MAX_NGRAM_REPEATS) -> bool:
    """Detecta o modo de falha classico: a mesma frase em loop."""
    tokens = _normalize(text).split()
    if len(tokens) < n * 2:
        return False
    counts: dict[tuple[str, ...], int] = {}
    for i in range(len(tokens) - n + 1):
        gram = tuple(tokens[i : i + n])
        counts[gram] = counts.get(gram, 0) + 1
        if counts[gram] > max_repeats:
            return True
    return False


def _is_isolated(segments: list[Segment], idx: int) -> bool:
    """Um segmento e isolado se ha silencio relevante antes e depois dele."""
    seg = segments[idx]
    before = seg.start if idx == 0 else seg.start - segments[idx - 1].end
    after = _ISOLATION_GAP if idx == len(segments) - 1 else segments[idx + 1].start - seg.end
    return before >= _ISOLATION_GAP and after >= _ISOLATION_GAP


def _matches_blacklist(text: str, blacklist: list[str]) -> bool:
    norm = _normalize(text)
    if not norm:
        return True
    for phrase in blacklist:
        if phrase in norm or norm in phrase:
            return True
        if SequenceMatcher(None, norm, phrase).ratio() >= _BLACKLIST_SIMILARITY:
            return True
    return False


def filter_hallucinations(
    transcript: Transcript, cfg: Config
) -> tuple[Transcript, list[DroppedSegment]]:
    """Aplica a cascata e devolve o transcript limpo mais o relatorio do que caiu."""
    if not cfg.postprocess.drop_hallucinations:
        return transcript, []

    blacklist = load_blacklist()
    segments = transcript.segments
    kept: list[Segment] = []
    dropped: list[DroppedSegment] = []

    for idx, seg in enumerate(segments):
        text = seg.text.strip()

        # Estagio 5 — sanidade temporal (barato, faz primeiro)
        if seg.end <= seg.start:
            dropped.append(DroppedSegment(seg, "duracao invalida"))
            continue
        if not text:
            dropped.append(DroppedSegment(seg, "texto vazio"))
            continue

        # Estagio 2 — metricas do proprio modelo
        if seg.compression_ratio > cfg.postprocess.max_compression_ratio:
            dropped.append(
                DroppedSegment(seg, f"compression_ratio={seg.compression_ratio:.2f} (repetitivo)")
            )
            continue
        if seg.avg_logprob < cfg.postprocess.min_avg_logprob:
            dropped.append(
                DroppedSegment(seg, f"avg_logprob={seg.avg_logprob:.2f} (baixa confianca)")
            )
            continue
        if seg.no_speech_prob > cfg.postprocess.max_no_speech_prob:
            dropped.append(
                DroppedSegment(
                    seg, f"no_speech_prob={seg.no_speech_prob:.2f} (provavelmente ruido)"
                )
            )
            continue

        # Estagio 3 — repeticao de n-gramas
        if _has_repeated_ngram(text):
            dropped.append(DroppedSegment(seg, "n-grama repetido (loop do decoder)"))
            continue

        # Estagio 4 — blacklist, SO se o segmento estiver isolado
        if blacklist and _matches_blacklist(text, blacklist) and _is_isolated(segments, idx):
            dropped.append(DroppedSegment(seg, "frase-fantasma isolada"))
            continue

        kept.append(seg)

    cleaned = Transcript(
        segments=kept,
        language=transcript.language,
        duration=transcript.duration,
        source_path=transcript.source_path,
        source_timecode=transcript.source_timecode,
        backend=transcript.backend,
        model=transcript.model,
    )
    return cleaned, dropped
