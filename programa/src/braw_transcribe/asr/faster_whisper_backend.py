"""Backend faster-whisper (CTranslate2). Padrao da v1.

Os parametros anti-alucinacao aqui NAO sao preferencia de estilo. O decoder do Whisper
continua gerando tokens mesmo sem fala: o large-v3 produz 10.365 insercoes sob mascaramento
de sinal, com 35% de repeticao, e um segmento errado envenena o contexto das janelas
seguintes. Ver docs/03 e docs/07.
"""

from __future__ import annotations

import gc
from pathlib import Path

from ..config import Config
from ..models import Segment, Transcript, Word

# Limite rigido do initial_prompt do Whisper.
MAX_PROMPT_TOKENS = 224


class FasterWhisperBackend:
    name = "faster-whisper"

    def __init__(self) -> None:
        self._model = None
        self._batched = None
        self._model_name = ""

    def load(self, cfg: Config) -> None:
        try:
            from faster_whisper import BatchedInferencePipeline, WhisperModel
        except ImportError as exc:
            raise RuntimeError(
                "faster-whisper nao instalado. Rode:\n"
                "  uv pip install 'faster-whisper>=1.1.0' 'ctranslate2>=4.5.0'"
            ) from exc

        if cfg.asr.compute_type == "int8" and cfg.asr.device == "cuda":
            raise RuntimeError(
                "compute_type='int8' quebra com 'cuBLAS NOT_SUPPORTED' em GPU Blackwell "
                "(sm_120), que e o caso desta maquina. Use compute_type='float16'. Ver docs/09."
            )

        self._model = WhisperModel(
            cfg.asr.model,
            device=cfg.asr.device,
            compute_type=cfg.asr.compute_type,
        )
        self._model_name = cfg.asr.model
        if cfg.asr.batch_size > 1:
            self._batched = BatchedInferencePipeline(model=self._model)

    def transcribe(
        self,
        wav: Path,
        cfg: Config,
        *,
        initial_prompt: str | None = None,
    ) -> Transcript:
        if self._model is None:
            self.load(cfg)
        assert self._model is not None

        params: dict = {
            "language": cfg.asr.language,
            "beam_size": cfg.asr.beam_size,
            "word_timestamps": True,
            # --- mitigacoes de alucinacao (docs/03) ---
            "condition_on_previous_text": cfg.asr.condition_on_previous_text,
            "vad_filter": cfg.vad.enabled,
            "vad_parameters": {
                "min_silence_duration_ms": cfg.vad.min_silence_duration_ms,
                "speech_pad_ms": cfg.vad.speech_pad_ms,
            },
        }
        if initial_prompt:
            params["initial_prompt"] = initial_prompt

        engine = self._batched if self._batched is not None else self._model
        if self._batched is not None:
            params["batch_size"] = cfg.asr.batch_size

        raw_segments, info = engine.transcribe(str(wav), **params)

        segments: list[Segment] = []
        for s in raw_segments:  # gerador preguicoso: so aqui a transcricao realmente roda
            words = [
                Word(
                    start=float(w.start),
                    end=float(w.end),
                    text=w.word,
                    probability=float(getattr(w, "probability", 1.0) or 1.0),
                )
                for w in (s.words or [])
            ]
            segments.append(
                Segment(
                    start=float(s.start),
                    end=float(s.end),
                    text=s.text,
                    words=words,
                    no_speech_prob=float(getattr(s, "no_speech_prob", 0.0) or 0.0),
                    avg_logprob=float(getattr(s, "avg_logprob", 0.0) or 0.0),
                    compression_ratio=float(getattr(s, "compression_ratio", 0.0) or 0.0),
                )
            )

        return Transcript(
            segments=segments,
            language=getattr(info, "language", cfg.asr.language),
            duration=float(getattr(info, "duration", 0.0) or 0.0),
            source_path=wav,
            backend=self.name,
            model=self._model_name,
        )

    def unload(self) -> None:
        self._batched = None
        self._model = None
        gc.collect()
        try:
            import torch

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except ImportError:
            pass
