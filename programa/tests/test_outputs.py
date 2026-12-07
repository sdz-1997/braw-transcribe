from pathlib import Path

from braw_transcribe.models import Segment, Transcript, Word
from braw_transcribe.outputs import _srt_time, _vtt_time, write_all, write_srt


def make_transcript() -> Transcript:
    return Transcript(
        segments=[
            Segment(
                start=0.0,
                end=2.5,
                text="Bom dia, pessoal.",
                words=[Word(0.0, 1.0, "Bom"), Word(1.0, 2.5, "dia,")],
            ),
            Segment(start=3.0, end=5.25, text="Vamos começar a gravação."),
        ],
        language="pt",
        duration=5.25,
        source_path=Path("clipe.braw"),
        source_timecode="19:47:02:04",
        backend="faster-whisper",
        model="large-v3",
    )


def test_srt_time_uses_comma():
    assert _srt_time(0.0) == "00:00:00,000"
    assert _srt_time(1.5) == "00:00:01,500"
    assert _srt_time(3661.234) == "01:01:01,234"


def test_vtt_time_uses_dot():
    assert _vtt_time(1.5) == "00:00:01.500"


def test_srt_time_never_negative():
    assert _srt_time(-3.0) == "00:00:00,000"


def test_srt_structure(tmp_path):
    path = write_srt(make_transcript(), tmp_path / "out.srt")
    content = path.read_text(encoding="utf-8")
    assert content.startswith("1\n00:00:00,000 --> 00:00:02,500\n")
    assert "2\n00:00:03,000 --> 00:00:05,250" in content


def test_outputs_are_utf8_with_accents(tmp_path):
    """Acento em ANSI vira lixo no player. Ver docs/09."""
    write_all(make_transcript(), tmp_path, "clipe", ["srt", "vtt", "txt", "md", "json"])
    for ext in ("srt", "vtt", "txt", "md", "json"):
        raw = (tmp_path / f"clipe.{ext}").read_bytes()
        assert "gravação".encode() in raw, f"{ext} perdeu o acento"


def test_transcript_roundtrip():
    original = make_transcript()
    restored = Transcript.from_dict(original.to_dict())
    assert restored.text == original.text
    assert restored.source_timecode == "19:47:02:04"
    assert restored.segments[0].words[0].text == "Bom"
