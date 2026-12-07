"""Testes de integracao. Exigem FFmpeg; alguns exigem GPU e arquivos em samples/."""

from __future__ import annotations

from pathlib import Path

import pytest

from braw_transcribe.config import Config
from braw_transcribe.extract import ExtractError, extract_audio
from braw_transcribe.probe import probe

# tests -> programa -> raiz do projeto
PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENTRADA = PROJECT_ROOT / "entrada"
BRAW = next(iter(sorted(ENTRADA.glob("*.braw"))), None)
SILENCE = Path(__file__).parent / "fixtures" / "silencio_60s.wav"


@pytest.fixture
def cfg() -> Config:
    return Config()


@pytest.mark.ffmpeg
@pytest.mark.sample
@pytest.mark.skipif(BRAW is None, reason="nenhum .braw em entrada/")
def test_probe_finds_audio_in_braw(cfg):
    """BRAW e container MOV com PCM padrao — a descoberta que sustenta o projeto."""
    result = probe(BRAW, cfg)
    assert result.has_audio
    assert result.has_video
    assert "mov" in result.container
    audio = result.primary_audio
    assert audio is not None
    assert audio.codec_name.startswith("pcm_")


@pytest.mark.ffmpeg
@pytest.mark.sample
@pytest.mark.skipif(BRAW is None, reason="nenhum .braw em entrada/")
def test_audio_stream_is_not_index_zero(cfg):
    """No .braw o audio vem depois do video e de streams de dados.

    Este teste existe para travar a regressao de alguem 'simplificar' para -map 0:a:0 por
    indice fixo.
    """
    result = probe(BRAW, cfg)
    assert result.primary_audio.index != 0


@pytest.mark.ffmpeg
@pytest.mark.sample
@pytest.mark.skipif(BRAW is None, reason="nenhum .braw em entrada/")
def test_extract_produces_16k_mono(cfg, tmp_path):
    result = probe(BRAW, cfg)
    out = extract_audio(result, tmp_path / "a.wav", cfg)
    assert out.is_file()
    extracted = probe(out, cfg)
    assert extracted.primary_audio.sample_rate == 16000
    assert extracted.primary_audio.channels == 1
    # Duracao preservada dentro de uma tolerancia de um quadro
    assert abs(extracted.duration - result.duration) < 0.1


@pytest.mark.ffmpeg
@pytest.mark.sample
@pytest.mark.skipif(BRAW is None, reason="nenhum .braw em entrada/")
def test_timecode_is_extracted(cfg):
    """Meta G7: editores dependem do timecode para conformar legendas."""
    result = probe(BRAW, cfg)
    assert result.timecode is not None
    assert len(result.timecode.split(":")) == 4


@pytest.mark.ffmpeg
def test_invalid_track_raises_actionable_error(cfg, tmp_path):
    if BRAW is None:
        pytest.skip("nenhum .braw em samples/")
    result = probe(BRAW, cfg)
    with pytest.raises(ExtractError, match="Trilhas disponiveis"):
        extract_audio(result, tmp_path / "a.wav", cfg, audio_track=99)


@pytest.mark.ffmpeg
def test_missing_file_raises(cfg):
    from braw_transcribe.probe import ProbeError

    with pytest.raises(ProbeError, match="nao encontrado"):
        probe(Path("nao_existe_mesmo.braw"), cfg)


@pytest.mark.gpu
@pytest.mark.skipif(not SILENCE.is_file(), reason="fixture de silencio ausente")
def test_g4_silence_produces_no_segments(cfg):
    """META G4: 60 s de silencio puro devem produzir ZERO segmento.

    Este e o teste mais importante da suite. O maior modo de falha do Whisper em producao e
    inventar fala onde nao ha nenhuma.
    """
    from braw_transcribe.asr import get_backend
    from braw_transcribe.postprocess import filter_hallucinations

    backend = get_backend(cfg.asr.backend)
    try:
        backend.load(cfg)
        transcript = backend.transcribe(SILENCE, cfg)
        cleaned, _ = filter_hallucinations(transcript, cfg)
        assert cleaned.segments == [], (
            f"alucinou em silencio puro: {[s.text for s in cleaned.segments]}"
        )
    finally:
        backend.unload()
