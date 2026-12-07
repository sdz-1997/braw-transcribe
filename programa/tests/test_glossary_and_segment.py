from pathlib import Path

import pytest

from braw_transcribe.config import SubtitleConfig
from braw_transcribe.models import Segment, Transcript, Word
from braw_transcribe.postprocess.glossary import MAX_PROMPT_TOKENS, load_glossary
from braw_transcribe.postprocess.segment import split_for_subtitles


def test_glossary_parses_terms_and_corrections(tmp_path):
    f = tmp_path / "g.txt"
    f.write_text(
        "# comentario\nBlackmagic\nDaVinci Resolve\n\nblack magic -> Blackmagic\nbrau -> BRAW\n",
        encoding="utf-8",
    )
    g = load_glossary(f)
    assert "Blackmagic" in g.terms
    assert "DaVinci Resolve" in g.terms
    assert g.corrections["black magic"] == "Blackmagic"
    assert g.corrections["brau"] == "BRAW"


def test_glossary_corrections_are_case_insensitive_and_word_bounded(tmp_path):
    f = tmp_path / "g.txt"
    f.write_text("brau -> BRAW\n", encoding="utf-8")
    g = load_glossary(f)
    assert g.apply_to_text("gravei em Brau ontem") == "gravei em BRAW ontem"
    # nao deve tocar no meio de outra palavra
    assert g.apply_to_text("brauhaus") == "brauhaus"


def test_glossary_truncates_prompt_and_reports(tmp_path):
    """Truncar em silencio faria o usuario achar que os termos estao ativos."""
    f = tmp_path / "g.txt"
    f.write_text("\n".join(f"termo{i}" for i in range(500)), encoding="utf-8")
    g = load_glossary(f)
    prompt = g.as_prompt()
    assert g.truncated > 0
    assert len(prompt.split()) < MAX_PROMPT_TOKENS


def test_missing_glossary_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_glossary(tmp_path / "nao_existe.txt")


def test_empty_glossary_is_noop():
    g = load_glossary(None)
    assert g.as_prompt() == ""
    assert g.apply_to_text("nada muda") == "nada muda"


def _long_segment() -> Transcript:
    words = []
    t = 0.0
    for i in range(40):
        words.append(Word(t, t + 0.3, f"palavra{i}"))
        t += 0.3
    return Transcript(
        segments=[Segment(start=0.0, end=t, text=" ".join(w.text for w in words), words=words)],
        language="pt",
        duration=t,
        source_path=Path("x.braw"),
    )


def test_splits_oversized_segment():
    cfg = SubtitleConfig()
    out = split_for_subtitles(_long_segment(), cfg)
    assert len(out.segments) > 1


def test_respects_line_limits():
    cfg = SubtitleConfig()
    out = split_for_subtitles(_long_segment(), cfg)
    for seg in out.segments:
        lines = seg.text.split("\n")
        assert len(lines) <= cfg.max_lines
        for line in lines:
            assert len(line) <= cfg.max_line_length, f"linha longa demais: {line!r}"


def test_no_overlapping_subtitles():
    cfg = SubtitleConfig()
    out = split_for_subtitles(_long_segment(), cfg)
    for a, b in zip(out.segments, out.segments[1:], strict=False):
        assert a.end <= b.start, f"sobreposicao entre {a.text!r} e {b.text!r}"


def test_respects_max_duration():
    cfg = SubtitleConfig()
    out = split_for_subtitles(_long_segment(), cfg)
    for seg in out.segments:
        assert seg.duration <= cfg.max_duration + 0.5


def test_no_micro_subtitles():
    """Regressao: a checagem de CPS gerava legendas de 0,3 s com duas palavras.

    Dividir nao reduz CPS — as duas metades tem a mesma taxa de fala. Ver segment.py.
    """
    cfg = SubtitleConfig()
    out = split_for_subtitles(_long_segment(), cfg)
    for seg in out.segments:
        assert seg.duration >= cfg.min_duration - 0.01, (
            f"legenda curta demais ({seg.duration:.3f}s): {seg.text!r}"
        )


def test_fast_speech_is_not_split_into_fragments():
    """Fala rapida deve gerar legendas normais, nao picadinho."""
    words = []
    t = 0.0
    for i in range(30):
        words.append(Word(t, t + 0.15, f"pal{i}"))  # 0,15s por palavra = muito rapido
        t += 0.15
    tr = Transcript(
        segments=[Segment(0.0, t, " ".join(w.text for w in words), words)],
        language="pt",
        duration=t,
        source_path=Path("x.braw"),
    )
    out = split_for_subtitles(tr, SubtitleConfig())
    assert all(len(s.text.split()) >= 2 for s in out.segments)
