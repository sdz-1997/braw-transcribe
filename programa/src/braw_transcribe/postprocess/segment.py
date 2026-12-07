"""Quebra de legenda por CPS / CPL / duracao (docs/07).

Usa os timestamps por palavra para posicionar os cortes — e exatamente para isso que
word_timestamps=True existe.
"""

from __future__ import annotations

import re

from ..config import SubtitleConfig
from ..models import Segment, Transcript, Word

# Preferencia de ponto de quebra, do melhor para o pior.
_STRONG_PUNCT = re.compile(r"[.!?…]$")
_WEAK_PUNCT = re.compile(r"[,;:]$")
_CONJUNCTIONS = {"e", "mas", "porque", "que", "ou", "pois", "entao", "então", "quando", "se"}


def _cps(text: str, duration: float) -> float:
    if duration <= 0:
        return float("inf")
    return len(text) / duration


def _break_score(word: Word, next_word: Word | None) -> int:
    """Quanto maior, melhor o ponto de quebra depois desta palavra."""
    t = word.text.strip()
    if _STRONG_PUNCT.search(t):
        return 4
    if _WEAK_PUNCT.search(t):
        return 3
    if next_word and next_word.text.strip().lower() in _CONJUNCTIONS:
        return 2
    return 1


def _wrap_lines(text: str, cfg: SubtitleConfig) -> str:
    """Distribui o texto em ate max_lines linhas de no maximo max_line_length."""
    words = text.split()
    if not words:
        return text
    lines: list[str] = []
    current = ""
    for w in words:
        candidate = f"{current} {w}".strip()
        if len(candidate) <= cfg.max_line_length or not current:
            current = candidate
        else:
            lines.append(current)
            current = w
    if current:
        lines.append(current)
    return "\n".join(lines[: cfg.max_lines])


def _make_segment(words: list[Word], seg: Segment) -> Segment:
    text = " ".join(w.text.strip() for w in words).strip()
    text = re.sub(r"\s+([,.!?;:])", r"\1", text)
    return Segment(
        start=words[0].start,
        end=words[-1].end,
        text=text,
        words=list(words),
        speaker=seg.speaker,
        no_speech_prob=seg.no_speech_prob,
        avg_logprob=seg.avg_logprob,
        compression_ratio=seg.compression_ratio,
    )


def _split_segment(seg: Segment, cfg: SubtitleConfig) -> list[Segment]:
    """Divide um segmento longo demais em comprimento ou duracao.

    CPS deliberadamente NAO e criterio de corte: dividir nao muda a taxa de fala — as duas
    metades tem o mesmo chars/segundo. Usar CPS aqui gerava legendas de 0,3 s com duas
    palavras. CPS e diagnostico (ver cps_violations), nao gatilho.
    """
    max_chars = cfg.max_line_length * cfg.max_lines
    fits = len(seg.text.strip()) <= max_chars and seg.duration <= cfg.max_duration
    if fits or not seg.words:
        return [seg]

    parts: list[Segment] = []
    buffer: list[Word] = []

    for i, word in enumerate(seg.words):
        if buffer:
            candidate = " ".join(w.text.strip() for w in [*buffer, word]).strip()
            candidate_dur = word.end - buffer[0].start
            # Verifica ANTES de adicionar, para nunca ultrapassar o limite
            if len(candidate) > max_chars or candidate_dur > cfg.max_duration:
                parts.append(_make_segment(buffer, seg))
                buffer = []

        buffer.append(word)

        nxt = seg.words[i + 1] if i + 1 < len(seg.words) else None
        text = " ".join(w.text.strip() for w in buffer).strip()
        if nxt and len(text) >= max_chars * 0.5 and _break_score(word, nxt) >= 3:
            parts.append(_make_segment(buffer, seg))
            buffer = []

    if buffer:
        parts.append(_make_segment(buffer, seg))
    return parts or [seg]


def _rebalance(prev: Segment, seg: Segment, cfg: SubtitleConfig) -> tuple[Segment, Segment] | None:
    """Redistribui as palavras entre duas legendas quando uma ficou orfa.

    Caso real: a ultima legenda ficava com uma unica palavra porque juntar com a anterior
    estouraria o limite de caracteres. Nem fundir nem deixar sozinha servem — reequilibrar
    resolve os dois.
    """
    combined = [*prev.words, *seg.words]
    if len(combined) < 2:
        return None
    max_chars = cfg.max_line_length * cfg.max_lines

    best: tuple[int, list[Word], list[Word]] | None = None
    for cut in range(1, len(combined)):
        left, right = combined[:cut], combined[cut:]
        len_l = len(" ".join(w.text.strip() for w in left))
        len_r = len(" ".join(w.text.strip() for w in right))
        if len_l > max_chars or len_r > max_chars:
            continue
        if (left[-1].end - left[0].start) > cfg.max_duration:
            continue
        if (right[-1].end - right[0].start) > cfg.max_duration:
            continue
        score = abs(len_l - len_r)
        if best is None or score < best[0]:
            best = (score, left, right)

    if best is None:
        return None
    _, left, right = best
    return _make_segment(left, prev), _make_segment(right, seg)


def _merge_short(segments: list[Segment], cfg: SubtitleConfig) -> list[Segment]:
    """Junta legendas curtas demais com a vizinha, quando o resultado ainda cabe.

    Melhor que esticar a duracao: manter o texto junto respeita a fala e evita piscar.
    """
    max_chars = cfg.max_line_length * cfg.max_lines
    out: list[Segment] = []
    for seg in segments:
        if not out:
            out.append(seg)
            continue
        prev = out[-1]
        combined_len = len(prev.text) + 1 + len(seg.text)
        gap = seg.start - prev.end
        # Qualquer um dos dois curto demais justifica a juncao. Olhar so o anterior deixava
        # uma legenda curta no FIM do segmento sem vizinho para absorve-la.
        if (
            (prev.duration < cfg.min_duration or seg.duration < cfg.min_duration)
            and combined_len <= max_chars
            and (seg.end - prev.start) <= cfg.max_duration
            and gap < 0.5
            and prev.speaker == seg.speaker
        ):
            out[-1] = Segment(
                start=prev.start,
                end=seg.end,
                text=re.sub(r"\s+([,.!?;:])", r"\1", f"{prev.text} {seg.text}".strip()),
                words=[*prev.words, *seg.words],
                speaker=prev.speaker,
                no_speech_prob=prev.no_speech_prob,
                avg_logprob=prev.avg_logprob,
                compression_ratio=prev.compression_ratio,
            )
        elif (
            seg.duration < cfg.min_duration
            and gap < 0.5
            and prev.speaker == seg.speaker
            and prev.words
            and seg.words
        ):
            # Nao coube fundir: reequilibra para nao deixar a legenda orfa
            balanced = _rebalance(prev, seg, cfg)
            if balanced:
                out[-1], new_seg = balanced
                out.append(new_seg)
            else:
                out.append(seg)
        else:
            out.append(seg)
    return out


def cps_violations(transcript: Transcript, cfg: SubtitleConfig) -> list[Segment]:
    """Legendas rapidas demais para ler.

    Diagnostico apenas: a fala e que e rapida, e nenhum corte resolve isso.
    """
    return [
        s for s in transcript.segments if _cps(s.text.replace("\n", " "), s.duration) > cfg.max_cps
    ]


def split_for_subtitles(transcript: Transcript, cfg: SubtitleConfig) -> Transcript:
    """Aplica as regras de legenda: divide o que e longo, junta o que e curto, quebra linhas."""
    parts: list[Segment] = []
    for seg in transcript.segments:
        parts.extend(_split_segment(seg, cfg))

    parts = _merge_short(parts, cfg)

    for part in parts:
        # O que sobrou curto e nao pode ser juntado: estica ate o minimo legivel
        if part.duration < cfg.min_duration:
            part.end = part.start + cfg.min_duration
        part.text = _wrap_lines(part.text, cfg)

    # Corrige sobreposicoes geradas pelo alongamento acima
    for i in range(len(parts) - 1):
        if parts[i].end > parts[i + 1].start:
            parts[i].end = max(parts[i].start, parts[i + 1].start - 0.042)  # ~1 quadro a 24 fps

    transcript.segments = parts
    return transcript
