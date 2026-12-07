"""Backend NVIDIA Parakeet TDT — candidato do bake-off (docs/03).

Usa Hugging Face Transformers, NAO o NeMo. O NeMo arrasta uma arvore de dependencias que
costuma rebaixar o torch, e rebaixar o torch aqui quebra o suporte a Blackwell (sm_120) que
custou caro para funcionar. O Transformers carrega o mesmo checkpoint.

RESSALVA IMPORTANTE: a NVIDIA declara no model card que o treino em portugues usou portugues
EUROPEU. O 4,76% de WER publicado e em pt-PT. Para pt-BR o numero e desconhecido — e
justamente por isso este backend existe: para ser medido, nao para ser adotado no escuro.
"""

from __future__ import annotations

import gc
import re
import wave
from pathlib import Path

from ..config import Config
from ..models import Segment, Transcript, Word

DEFAULT_MODEL = "nvidia/parakeet-tdt-0.6b-v3"

# Divisao por pontuacao forte, mantendo o delimitador junto da frase.
_SENTENCA = re.compile(r"(?<=[.!?])\s+")


def _audio_duration(wav: Path) -> float:
    """Duracao do WAV lida do cabecalho, sem carregar as amostras."""
    try:
        with wave.open(str(wav), "rb") as f:
            return f.getnframes() / float(f.getframerate() or 1)
    except (OSError, wave.Error):
        return 0.0


class ParakeetBackend:
    name = "parakeet"

    def __init__(self) -> None:
        self._pipe = None
        self._model_name = ""

    def load(self, cfg: Config) -> None:
        try:
            import torch
            from transformers import pipeline
        except ImportError as exc:
            raise RuntimeError(
                "Parakeet precisa do transformers. Instale com:\n"
                "  uv pip install 'transformers>=4.57' datasets soundfile\n"
                "(nao instale o nemo_toolkit: ele rebaixa o torch e quebra o suporte sm_120)"
            ) from exc

        model_name = cfg.asr.model
        if model_name in ("large-v3", "large-v3-turbo") or not model_name:
            # Nome herdado da config do Whisper; cai no checkpoint padrao do Parakeet
            model_name = DEFAULT_MODEL

        device = 0 if cfg.asr.device == "cuda" and torch.cuda.is_available() else -1
        dtype = torch.float16 if device >= 0 else torch.float32

        self._pipe = pipeline(
            "automatic-speech-recognition",
            model=model_name,
            device=device,
            dtype=dtype,
        )
        self._model_name = model_name

    def transcribe(
        self,
        wav: Path,
        cfg: Config,
        *,
        initial_prompt: str | None = None,
    ) -> Transcript:
        """Transcreve. `initial_prompt` e ignorado: o Parakeet nao aceita viés por prompt."""
        if self._pipe is None:
            self.load(cfg)
        assert self._pipe is not None

        # Tenta timestamps por palavra; cai para texto puro se o modelo nao suportar.
        # Medido em 02/08/2026 com transformers 5.15: o tokenizer do Parakeet estoura com
        # `TypeError: string indices must be integers` quando se pede return_timestamps.
        result = None
        for kwargs in ({"return_timestamps": "word"}, {}):
            try:
                result = self._pipe(str(wav), chunk_length_s=300, **kwargs)
                break
            except (TypeError, ValueError, KeyError):
                continue
        if result is None:
            raise RuntimeError(f"Parakeet nao conseguiu transcrever {wav.name}")

        duration = _audio_duration(wav)
        segments = self._segments_from_result(result, duration)
        duration = max(duration, max((s.end for s in segments), default=0.0))
        return Transcript(
            segments=segments,
            language=cfg.asr.language,
            duration=duration,
            source_path=wav,
            backend=self.name,
            model=self._model_name,
        )

    @staticmethod
    def _segments_from_result(result: dict, duration: float = 0.0) -> list[Segment]:
        """Converte a saida do pipeline para o modelo de dados do projeto.

        Com `chunks`, agrupa palavras em frases. Sem `chunks` (o caso atual — ver transcribe),
        divide o texto em frases e ESTIMA os tempos por proporcao de caracteres.

        ⚠️ Tempo estimado NAO serve para legenda quadro a quadro. Serve para localizar o
        trecho na decupagem e para medir WER, que ignora tempo. Ver documentacao/11.
        """
        chunks = result.get("chunks") or []
        if not chunks:
            return ParakeetBackend._segments_from_plain_text(
                (result.get("text") or "").strip(), duration
            )

        segments: list[Segment] = []
        buffer: list[Word] = []

        def flush() -> None:
            if not buffer:
                return
            segments.append(
                Segment(
                    start=buffer[0].start,
                    end=buffer[-1].end,
                    text=" ".join(w.text.strip() for w in buffer).strip(),
                    words=list(buffer),
                )
            )
            buffer.clear()

        for chunk in chunks:
            stamp = chunk.get("timestamp") or (None, None)
            start, end = stamp[0], stamp[1]
            if start is None:
                continue
            word = Word(
                start=float(start),
                end=float(end if end is not None else start),
                text=str(chunk.get("text", "")),
            )
            buffer.append(word)
            # Quebra em pontuacao forte, ou quando o bloco fica longo demais para ler
            if word.text.strip().endswith((".", "?", "!")) or len(buffer) >= 60:
                flush()
        flush()
        return segments

    @staticmethod
    def _segments_from_plain_text(text: str, duration: float) -> list[Segment]:
        """Divide texto sem timestamps em frases, estimando tempo por proporcao de caracteres.

        Aproximacao grosseira: assume ritmo de fala constante. Erra em pausa longa e em fala
        acelerada. Boa o bastante para achar o trecho na decupagem; ruim para legenda.
        """
        if not text:
            return []
        frases = [f.strip() for f in _SENTENCA.split(text) if f.strip()]
        if not frases or duration <= 0:
            return [Segment(start=0.0, end=max(duration, 0.0), text=text)]

        total_chars = sum(len(f) for f in frases) or 1
        segments: list[Segment] = []
        cursor = 0.0
        for frase in frases:
            fatia = duration * (len(frase) / total_chars)
            segments.append(Segment(start=cursor, end=min(cursor + fatia, duration), text=frase))
            cursor += fatia
        return segments

    def unload(self) -> None:
        self._pipe = None
        gc.collect()
        try:
            import torch

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except ImportError:
            pass
