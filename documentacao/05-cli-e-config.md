# 05 — CLI e configuração

Este documento é o **contrato de interface**. O executor deve implementar exatamente isto; qualquer
desvio precisa ser justificado e anotado.

## Comandos

```bash
braw-transcribe run <entrada> [opções]     # transcreve arquivo ou pasta
braw-transcribe probe <arquivo>            # inspeciona: tem áudio? canais? TC?
braw-transcribe models                     # lista modelos baixados e VRAM estimada
braw-transcribe bench <pasta_gabarito>     # roda o bake-off de WER
braw-transcribe cache [--clear] [--size]   # gerencia o cache
braw-transcribe doctor                     # valida ambiente: CUDA, ffmpeg, VRAM, versões
```

`doctor` não é luxo. Dado o campo minado de dependências do Blackwell (doc 09), ele é a primeira coisa
que o usuário roda quando algo quebra — e deve ser implementado logo na Fase 0.

## `run` — opções

### Entrada e saída
| Flag | Padrão | Descrição |
|---|---|---|
| `<entrada>` | — | Arquivo ou pasta |
| `-o, --output DIR` | ao lado da entrada | Pasta de saída |
| `-r, --recursive` | `false` | Percorre subpastas |
| `-f, --format LISTA` | `srt,json` | `srt,vtt,json,txt,md` |
| `--audio-from ARQ` | — | Usa áudio externo (duplo-sistema), mantendo nome/TC do vídeo |
| `--audio-track N` | downmix de todas | Escolhe trilha específica |
| `--overwrite` | `false` | Sobrescreve saídas existentes |

### Modelo
| Flag | Padrão | Descrição |
|---|---|---|
| `--backend NOME` | `faster-whisper` | `faster-whisper`, `whisperx`, `parakeet` |
| `--model NOME` | `large-v3` | Nome/caminho do modelo |
| `--device` | `cuda` | `cuda` ou `cpu` |
| `--compute-type` | `float16` | ⚠️ **não use `int8` nesta GPU** — ver doc 09 |
| `--language` | `pt` | Idioma |
| `--batch-size N` | `8` | Lote de inferência |

### Qualidade
| Flag | Padrão | Descrição |
|---|---|---|
| `--vad / --no-vad` | `--vad` | VAD Silero. **Desligar aumenta muito a alucinação** |
| `--glossary ARQ` | — | Termos, nomes próprios, jargão (um por linha) |
| `--align` | `false` | Alinhamento wav2vec2 (timestamps precisos por palavra) |
| `--diarize` | `false` | Identifica falantes (exige token HF do pyannote) |
| `--min-speakers N` / `--max-speakers N` | — | Dicas para a diarização |
| `--denoise` | `false` | Redução de ruído antes do ASR |

### Legendas
| Flag | Padrão | Descrição |
|---|---|---|
| `--max-line-length N` | `42` | Caracteres por linha |
| `--max-lines N` | `2` | Linhas por legenda |
| `--max-cps N` | `17` | Caracteres por segundo |
| `--min-duration S` | `0.833` | Duração mínima (5/6 s) |
| `--max-duration S` | `7.0` | Duração máxima |

### Operação
| Flag | Padrão | Descrição |
|---|---|---|
| `--config ARQ` | `./config.toml` | Arquivo de configuração |
| `--force` | `false` | Ignora o cache |
| `--force-from ETAPA` | — | Reprocessa a partir de `extract`/`vad`/`asr`/`post` |
| `--jobs N` | `4` | Workers de CPU |
| `--dry-run` | `false` | Mostra o que faria |
| `-v, --verbose` / `-q, --quiet` | — | Verbosidade |
| `--json-log` | `false` | Log estruturado |

## Precedência de configuração

```
flag de CLI  >  ./config.toml  >  ~/.braw-transcribe/config.toml  >  padrões
```

## `config.example.toml`

```toml
[input]
audio_track = "downmix"       # "downmix" | número do índice
recursive = false

[output]
formats = ["srt", "json"]
directory = ""                # vazio = ao lado da entrada
overwrite = false

[asr]
backend = "faster-whisper"
model = "large-v3"
device = "cuda"
compute_type = "float16"      # ⚠️ int8 quebra em Blackwell/sm_120 — ver doc 09
language = "pt"
batch_size = 8
beam_size = 5
condition_on_previous_text = false   # ⚠️ NÃO mude — mitigação de alucinação

[vad]
enabled = true
min_silence_duration_ms = 500
speech_pad_ms = 200

[postprocess]
glossary_file = ""
drop_hallucinations = true
max_compression_ratio = 2.4   # acima disso, provável repetição
min_avg_logprob = -1.0
max_no_speech_prob = 0.6

[subtitle]
max_line_length = 42
max_lines = 2
max_cps = 17
min_duration = 0.833
max_duration = 7.0

[performance]
jobs = 4
cache_dir = ".cache"
```

## Formato do glossário

Texto puro, um termo por linha. Comentários com `#`. Suporta correção dirigida com `->`:

```
# Nomes próprios
Blackmagic
DaVinci Resolve
Fulano

# Correções (o_que_o_modelo_erra -> o_que_deveria_ser)
black magic -> Blackmagic
da vinci -> DaVinci
brau -> BRAW
```

Uso duplo, e a distinção importa:

1. **`initial_prompt`** do Whisper, para enviesar o decoder. ⚠️ **Limite rígido de 224 tokens** — se o
   glossário for maior, trunque pelos termos mais relevantes e avise o usuário. Não falhe em silêncio.
2. **Correção pós-hoc** das regras `->`, aplicada ao texto final com correspondência sem diferenciar
   maiúsculas e respeitando limites de palavra.

## Saída no terminal

```
braw-transcribe run S:\footage\dia_03\ --recursive

  Encontrados 12 clipes (3h 42min de áudio)
  Backend: faster-whisper large-v3 (cuda, float16)

  [ 1/12] entrevista_01.braw            0:14:22  ████████████ 100%   28s  (30.8x)
  [ 2/12] entrevista_02.braw            0:22:10  ████████░░░░  68%    ...
  [ 3/12] broll_05.braw                 —        sem trilha de áudio (pulado)

  Concluído: 11 ok · 1 pulado · 0 falhas
  Tempo total: 7min 12s (média 31.0x tempo real)
  Saídas em: S:\footage\dia_03\transcricoes\
```
