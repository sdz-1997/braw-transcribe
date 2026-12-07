# 04 — Arquitetura

## Princípio norteador

Um pipeline linear de etapas puras, cada uma com entrada e saída em disco, com cache por hash entre
elas. Isso dá três coisas de graça: retomada após falha, capacidade de refazer só a última etapa
(re-gerar legendas sem re-transcrever 1 h de áudio) e testabilidade por etapa.

Só existem abstrações plugáveis onde há incerteza técnica **medida e documentada**, não por gosto.
O resto é código concreto.

> **Atualização de 02/08/2026 — `AudioExtractor` foi removido.**
> O plano previa essa interface para acomodar dois caminhos de extração (FFmpeg vs. BRAW SDK). O
> Spike 0 provou que o FFmpeg resolve, e o `.braw` é literalmente um container MOV. Sem incerteza,
> a interface não se paga: `extract.py` virou módulo concreto e o `braw_sdk.py` nunca foi escrito.
> Resta **uma** abstração plugável: `ASRBackend` — cuja incerteza (pt-BR vs. pt-PT) segue aberta até
> a Fase 4.

## Fluxo

```
   arquivo.braw
        │
        ▼
   ┌─────────┐   ffprobe: streams, canais, duração, timecode, tem áudio?
   │  probe  │   → falha cedo e com mensagem clara se não houver trilha
   └────┬────┘
        ▼
   ┌─────────┐   Caminho A: ffmpeg -vn      (padrão)
   │ extract │   Caminho B: BRAW SDK        (fallback)
   └────┬────┘   → WAV pcm_s16le, mono, 16 kHz
        ▼
   ┌─────────┐   loudnorm (EBU R128) → denoise opcional → VAD Silero
   │ prepro  │   → lista de segmentos de fala [(início, fim)]
   └────┬────┘
        ▼
   ┌─────────┐   ASRBackend.transcribe()
   │   asr   │   → Transcript com palavras e timestamps
   └────┬────┘
        ▼
   ┌─────────┐   anti-alucinação → glossário → quebra de legenda
   │ postpro │
   └────┬────┘
        ▼
   ┌─────────┐   SRT · VTT · JSON · TXT · MD · marcadores Premiere
   │ outputs │
   └─────────┘
```

Cada caixa grava seu resultado em `.cache/<hash>/<etapa>.json`. Rodar de novo pula tudo que já existe.

## Layout do projeto

```
braw-transcribe/
├── pyproject.toml                 # uv, Python 3.12 (NÃO 3.14 — ver doc 09)
├── config.example.toml
├── src/braw_transcribe/
│   ├── cli.py                     # Typer
│   ├── config.py                  # pydantic-settings + TOML
│   ├── models.py                  # Word, Segment, Transcript, ProbeResult
│   ├── pipeline.py                # orquestração + cache + retomada
│   ├── probe.py                   # wrapper de ffprobe
│   ├── doctor.py                  # validação de ambiente
│   ├── extract.py                 # demux via ffmpeg -vn (era extract/, ver nota acima)
│   ├── preprocess.py              # loudnorm, VAD
│   ├── asr/
│   │   ├── base.py                # Protocol ASRBackend
│   │   ├── faster_whisper.py      # padrão
│   │   ├── whisperx.py            # --align / --diarize
│   │   └── parakeet.py            # candidato do bake-off
│   ├── postprocess/
│   │   ├── hallucination.py
│   │   ├── glossary.py
│   │   └── segment.py             # regras de CPS/CPL
│   └── outputs/
│       ├── srt.py  vtt.py  json.py  txt.py  markdown.py
│       └── premiere.py            # opcional (Fase 6)
├── tests/
├── bench/                         # harness de WER do bake-off
│   ├── reference/                 # gabaritos humanos (.txt)
│   └── run_bench.py
└── entrada/                       # .braw de teste (pedir ao usuário)
```

## Modelo de dados

Tudo em dataclasses. Este é o contrato entre etapas — mudar aqui quebra o cache, então versione.

```python
@dataclass(frozen=True)
class Word:
    start: float  # segundos desde o início do áudio
    end: float
    text: str
    probability: float  # confiança 0..1


@dataclass
class Segment:
    start: float
    end: float
    text: str
    words: list[Word]
    speaker: str | None = None  # preenchido só com --diarize
    no_speech_prob: float = 0.0
    avg_logprob: float = 0.0
    compression_ratio: float = 0.0  # usado pelo filtro anti-alucinação


@dataclass
class Transcript:
    segments: list[Segment]
    language: str  # "pt"
    duration: float
    source_path: Path
    source_timecode: str | None  # TC de origem do BRAW (HH:MM:SS:FF)
    backend: str  # qual engine gerou — rastreabilidade
    model: str


@dataclass
class ProbeResult:
    has_audio: bool
    audio_streams: list[AudioStream]
    duration: float
    timecode: str | None
    container: str
```

## As duas interfaces plugáveis

```python
class AudioExtractor(Protocol):
    def can_handle(self, path: Path, probe: ProbeResult) -> bool: ...
    def extract(self, path: Path, out_wav: Path, *, track: int = 0) -> Path: ...


class ASRBackend(Protocol):
    name: str

    def load(self, model: str, device: str, compute_type: str) -> None: ...
    def transcribe(
        self,
        wav: Path,
        *,
        language: str = "pt",
        vad_segments: list[tuple[float, float]] | None = None,
        initial_prompt: str | None = None,
    ) -> Transcript: ...
    def unload(self) -> None: ...  # liberar VRAM entre backends no bake-off
```

`unload()` não é enfeite: o bake-off carrega 4 modelos em sequência em 16 GB de VRAM. Sem liberar,
estoura.

## Cache e retomada

Chave: `sha256(caminho_absoluto + tamanho + mtime + versão_config_relevante)[:16]`.

```
.cache/
└── a3f8e91c4b2d.../
    ├── meta.json          # probe + config usada
    ├── audio.wav          # extraído
    ├── vad.json           # segmentos de fala
    ├── transcript.json    # saída crua do ASR ← o caro
    └── final.json         # pós-processado
```

Incluir na chave só a config que **afeta aquela etapa** — trocar o formato de saída não deve invalidar
a transcrição. Esse detalhe é a diferença entre um cache útil e um cache decorativo.

`--force` ignora o cache. `--force-from asr` reprocessa a partir de uma etapa.

## Concorrência

- **GPU: serial.** Um clipe por vez. Paralelizar transcrição em uma única GPU só troca throughput por
  risco de OOM.
- **CPU: paralelo.** Extração de áudio e escrita de saídas via `ThreadPoolExecutor`, padrão 4 workers.
- **Padrão de lote:** extrair tudo em paralelo → transcrever em fila → escrever saídas em paralelo.

## Tratamento de erro

Um clipe ruim não pode derrubar um lote de 50. Cada item é isolado; falhas viram um relatório ao
final com caminho, etapa e causa. Código de saída: `0` = tudo ok, `1` = erro fatal, `2` = concluiu
com falhas parciais.

Mensagens devem ser acionáveis. `"clipe não possui trilha de áudio: X"` serve. Um stack trace do
FFmpeg não serve.
