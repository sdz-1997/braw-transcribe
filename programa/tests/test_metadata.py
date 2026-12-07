from pathlib import Path

from braw_transcribe.metadata import (
    ClipMetadata,
    _clean,
    _parse_fps,
    _parse_good_take,
    summarize,
)


def make(**kw) -> ClipMetadata:
    base = {
        "path": Path("C021.braw"),
        "filename": "C021.braw",
        "size_bytes": 6_912_000_000,
        "duration": 79.5,
    }
    return ClipMetadata(**{**base, **kw})


def test_parse_fps_handles_fractions():
    assert _parse_fps("30/1") == 30.0
    assert _parse_fps("30000/1001") == 29.97
    assert _parse_fps(None) == 0.0
    assert _parse_fps("0/0") == 0.0


def test_clean_normalizes_camera_empty_fields():
    """A camera grava campos nao preenchidos como '' ou 'None'."""
    assert _clean("None") == ""
    assert _clean("") == ""
    assert _clean(None) == ""
    assert _clean("  Sigma 18-35mm  ") == "Sigma 18-35mm"


def test_parse_good_take():
    assert _parse_good_take("true") is True
    assert _parse_good_take("false") is False
    assert _parse_good_take("") is None
    assert _parse_good_take(None) is None


def test_video_is_decodable_is_false_for_braw():
    """O codec do BRAW aparece como 'unknown' — nao da para tirar miniatura dele."""
    assert make(video_codec="unknown").video_is_decodable is False
    assert make(video_codec="").video_is_decodable is False
    assert make(video_codec="h264").video_is_decodable is True


def test_size_and_duration_formatting():
    m = make(size_bytes=6_912_000_000, duration=79.5)
    assert 6.4 < m.size_gb < 6.5
    assert m.duration_str == "1:19.5"


def test_resolution_and_iso_hint():
    m = make(width=6176, height=3472, analog_gain=10.079369)
    assert m.resolution == "6176x3472"
    assert m.iso_hint == "10.1x"
    assert make().resolution == "—"
    assert make().iso_hint == ""


def test_roundtrip_serialization():
    m = make(width=6176, height=3472, good_take=False, lens="Sigma 18-35mm f/1.8 DC")
    restored = ClipMetadata.from_dict(m.to_dict())
    assert restored.lens == m.lens
    assert restored.good_take is False
    assert restored.path == m.path


def test_summarize_counts_takes_and_gear():
    clips = [
        make(
            good_take=True,
            has_audio=True,
            camera_type="Pocket 6K Pro",
            camera_number="C",
            lens="Sigma",
        ),
        make(
            good_take=False,
            has_audio=True,
            camera_type="Pocket 6K Pro",
            camera_number="C",
            lens="Sigma",
        ),
        make(good_take=None, has_audio=False),
    ]
    s = summarize(clips)
    assert s.total_clips == 3
    assert (s.good_takes, s.bad_takes, s.unmarked_takes) == (1, 1, 1)
    assert s.without_audio == 1
    assert s.cameras["Pocket 6K Pro (C)"] == 2
    assert s.lenses["Sigma"] == 2


def test_summary_duration_formatting():
    s = summarize([make(duration=3600), make(duration=1237)])
    assert s.duration_str == "1h 20m 37s"
