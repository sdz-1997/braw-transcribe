from pathlib import Path

from braw_transcribe.config import Config
from braw_transcribe.models import Segment, Transcript
from braw_transcribe.postprocess.hallucination import (
    _has_repeated_ngram,
    filter_hallucinations,
    load_blacklist,
)


def wrap(segments: list[Segment]) -> Transcript:
    return Transcript(segments=segments, language="pt", duration=120.0, source_path=Path("x.braw"))


def test_blacklist_loads():
    bl = load_blacklist()
    assert bl
    assert any("amara" in phrase for phrase in bl)


def test_repeated_ngram_detected():
    assert _has_repeated_ngram("eu vou lá eu vou lá eu vou lá eu vou lá eu vou lá")


def test_normal_speech_not_flagged_as_repetition():
    assert not _has_repeated_ngram(
        "hoje a gente vai falar sobre gravação em formato raw e como isso muda o fluxo"
    )


def test_drops_high_compression_ratio():
    cfg = Config()
    seg = Segment(start=0, end=5, text="ha ha ha", compression_ratio=5.0)
    cleaned, dropped = filter_hallucinations(wrap([seg]), cfg)
    assert cleaned.segments == []
    assert "compression_ratio" in dropped[0].reason


def test_drops_low_confidence():
    cfg = Config()
    seg = Segment(start=0, end=5, text="talvez isso", avg_logprob=-3.0)
    cleaned, _ = filter_hallucinations(wrap([seg]), cfg)
    assert cleaned.segments == []


def test_drops_high_no_speech_prob():
    cfg = Config()
    seg = Segment(start=0, end=5, text="algo", no_speech_prob=0.95)
    cleaned, _ = filter_hallucinations(wrap([seg]), cfg)
    assert cleaned.segments == []


def test_blacklist_only_when_isolated():
    """Uma frase-fantasma cercada de fala e legitima; isolada, nao."""
    cfg = Config()
    isolated = Segment(start=60.0, end=63.0, text="Legendas pela comunidade Amara.org")
    cleaned, dropped = filter_hallucinations(wrap([isolated]), cfg)
    assert cleaned.segments == []
    assert "fantasma" in dropped[0].reason

    surrounded = [
        Segment(start=0.0, end=5.0, text="Então a gente conversou bastante sobre isso."),
        Segment(start=5.1, end=7.0, text="Obrigado por assistir"),
        Segment(start=7.1, end=10.0, text="E agora vamos para a próxima parte."),
    ]
    cleaned2, _ = filter_hallucinations(wrap(surrounded), cfg)
    assert len(cleaned2.segments) == 3


def test_drops_invalid_duration_and_empty():
    cfg = Config()
    segs = [Segment(start=5, end=5, text="oi"), Segment(start=6, end=8, text="   ")]
    cleaned, dropped = filter_hallucinations(wrap(segs), cfg)
    assert cleaned.segments == []
    assert len(dropped) == 2


def test_disabled_filter_keeps_everything():
    cfg = Config()
    cfg.postprocess.drop_hallucinations = False
    seg = Segment(start=0, end=5, text="ha ha ha", compression_ratio=9.0)
    cleaned, dropped = filter_hallucinations(wrap([seg]), cfg)
    assert len(cleaned.segments) == 1
    assert dropped == []
