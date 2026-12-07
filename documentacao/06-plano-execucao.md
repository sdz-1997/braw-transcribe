# 06 — Plano de execução

> **Executor: comece por aqui.** Fases em ordem. Cada tarefa tem critério de aceite verificável.
> Não pule a Fase 0 nem o Spike 0 — as duas existem para matar risco cedo, quando é barato.

## Visão das fases

| Fase | Objetivo | Entregável | Estimativa |
|---|---|---|---|
| **0** | Ambiente funcionando | `doctor` verde | 1–2 h |
| **1** | Áudio saindo do BRAW | WAV a partir de `.braw` | 2–3 h |
| **2** | Transcrição ponta a ponta | SRT a partir de `.braw` | 4–6 h |
| **3** | Qualidade pt-BR | Anti-alucinação + glossário + legendas | 4–6 h |
| **4** | Bake-off e escolha do modelo | Relatório de WER | 3–4 h |
| **5** | Lote, cache, robustez | Pasta inteira com retomada | 4–5 h |
| **6** | Opcionais | Diarização, Premiere | sob demanda |

Sequência crítica: **0 → 1 → 2**. A Fase 3 em diante pode ser reordenada conforme prioridade.

---

## Fase 0 — Ambiente

Detalhes de cada armadilha em [09-ambiente-windows.md](09-ambiente-windows.md).

### 0.1 Fixar o Python 3.12
O sistema tem **Python 3.14.4**, novo demais para PyTorch/CTranslate2. Use `uv` (já instalado).

```bash
uv python install 3.12
uv venv --python 3.12
```
**Aceite:** `uv run python --version` → `3.12.x`

### 0.2 Estabilizar o FFmpeg
Está em `C:\Users\%USERNAME%\Downloads\ffmpeg-8.1-essentials_build\...` — caminho frágil. Mover para
`C:\tools\ffmpeg\` e pôr no PATH do sistema.
**Aceite:** `ffmpeg -version` e `ffprobe -version` funcionam de um shell novo.

### 0.3 Instalar a stack CUDA correta para Blackwell
A RTX 5070 Ti é **sm_120**. Exige CTranslate2 ≥ 4.5.0, CUDA 12.8+, PyTorch ≥ 2.7.1 (cu128).
**Aceite:** `torch.cuda.is_available()` é `True` e `torch.cuda.get_device_capability()` → `(12, 0)`

### 0.4 Esqueleto do projeto
`pyproject.toml`, `src/braw_transcribe/`, Typer, Ruff. Comandos existem mas podem ser stubs.
**Aceite:** `uv run braw-transcribe --help` lista todos os comandos do doc 05.

### 0.5 Implementar `doctor`
Verifica: Python, FFmpeg/FFprobe, CUDA, capability, VRAM livre, versões de CTranslate2 e PyTorch,
cache de modelos. **Alerta explicitamente se `compute_type=int8` estiver configurado nesta GPU.**
**Aceite:** `uv run braw-transcribe doctor` imprime relatório verde; com FFmpeg fora do PATH, falha com mensagem clara.

---

## Fase 1 — Áudio do BRAW

### 1.0 ⚠️ SPIKE 0 — validar a hipótese central (fazer PRIMEIRO)
Antes de qualquer código. Ver [02-pesquisa-braw.md](02-pesquisa-braw.md#-spike-0--validar-antes-de-escrever-qualquer-outra-linha).

**Precisa de um `.braw` real. Peça ao usuário e coloque em `entrada/`.**

```bash
ffprobe -v error -show_streams -show_format "entrada/clipe.braw"
ffmpeg -v error -i "entrada/clipe.braw" -vn -ac 1 -ar 16000 -c:a pcm_s16le teste.wav
```

- **Aceite:** WAV gerado, duração correta, fala audível.
- **Se falhar:** anote o erro exato em `02-pesquisa-braw.md` e vá para o Caminho B (BRAW SDK).
  Avise o usuário — muda a estimativa do projeto.

### 1.1 `probe.py`
Wrapper de `ffprobe` → `ProbeResult`. Detecta trilhas, canais, sample rate, duração, timecode e
ausência de áudio.
**Aceite:** `braw-transcribe probe entrada/clipe.braw` mostra os dados; arquivo sem áudio reporta `has_audio: false` sem exceção.

### 1.2 `extract/ffmpeg.py`
Implementa `AudioExtractor` via `-vn`. Suporta `--audio-track` e downmix.
**Aceite:** gera WAV mono 16 kHz a partir de `.braw`, `.mov` e `.mp4`.

### 1.3 `extract/base.py` + seleção
`Protocol` e a lógica "tenta A, cai para B". `braw_sdk.py` fica como stub que levanta
`NotImplementedError` com instruções — só implementar se o Spike 0 falhar.
**Aceite:** troca de extractor por config, sem alterar chamador.

---

## Fase 2 — Transcrição ponta a ponta

### 2.1 `models.py`
Dataclasses do doc 04. **Aceite:** serializa/desserializa JSON sem perda.

### 2.2 `preprocess.py`
Resample para 16 kHz mono, `loudnorm` (EBU R128), denoise opcional.
**Aceite:** saída é 16 kHz mono; loudness normalizado de forma consistente.

### 2.3 VAD Silero
Produz `list[tuple[float, float]]` de segmentos de fala.
**Aceite:** em áudio com 30 s de silêncio no meio, o silêncio não aparece nos segmentos.

### 2.4 `asr/faster_whisper.py`
Backend padrão. **Fixar de saída:** `condition_on_previous_text=False`, `vad_filter=True`,
`word_timestamps=True`, `language="pt"`, `compute_type="float16"`.
**Aceite:** transcreve 1 min de fala pt-BR com timestamps por palavra.

### 2.5 `outputs/srt.py` + `json.py`
**Aceite:** SRT abre corretamente no VLC e no Premiere, sincronizado.

### 2.6 `pipeline.py` — costura
**Aceite:** `braw-transcribe run entrada/clipe.braw` produz `.srt` + `.json` correto. **Este é o primeiro marco real do projeto.**

### 2.7 Timecode
Propaga o TC de origem para o JSON e, opcionalmente, para o SRT.
**Aceite:** TC bate com o do clipe (G7).

---

## Fase 3 — Qualidade pt-BR

### 3.1 `postprocess/hallucination.py`
Filtros por `compression_ratio`, `avg_logprob`, `no_speech_prob`, n-gramas repetidos e blacklist
pt-BR configurável.
**Aceite:** 60 s de silêncio puro → **zero segmento** (G4).

### 3.2 `postprocess/glossary.py`
Carrega glossário, injeta em `initial_prompt` (⚠️ **trunca em 224 tokens e avisa**) e aplica as
regras `->` pós-hoc.
**Aceite:** com `black magic -> Blackmagic`, a saída não contém mais "black magic".

### 3.3 `postprocess/segment.py`
Quebra de legenda por CPS/CPL/duração. Regras em [07-qualidade-e-testes.md](07-qualidade-e-testes.md).
**Aceite:** nenhuma legenda viola os limites configurados.

### 3.4 Demais formatos
VTT, TXT, MD. **Aceite:** os cinco formatos saem consistentes entre si.

---

## Fase 4 — Bake-off

### 4.1 Gabarito de referência
**Bloqueio:** peça ao usuário **10 minutos de áudio representativo transcrito à mão**, em
`bench/reference/`. Sem isso, a fase não roda e a escolha de modelo vira chute.

O passo a passo para o usuário está em [`bench/COMO-FAZER-O-GABARITO.md`](../programa/bench/COMO-FAZER-O-GABARITO.md)
— aponte-o para lá em vez de explicar do zero. O atalho recomendado é ele **corrigir a saída do
pipeline da Fase 2**, não digitar do zero, o que reduz o trabalho de ~1 h para ~25 min. Por isso esta
fase vem depois da 2: a própria ferramenta gera o rascunho do gabarito.

### 4.2 `bench/run_bench.py`
Calcula WER com normalização pt-BR (caixa, pontuação, números por extenso, acentos) e mede tempo.
**Aceite:** roda um backend e reporta WER + RTF.

### 4.3 `asr/parakeet.py`
Backend NeMo. **Isole as dependências** — NeMo é pesado e briga com outras libs. Extra opcional do pyproject.
**Aceite:** transcreve o mesmo áudio pela interface `ASRBackend`.

### 4.4 Rodar e decidir
Comparar `faster-whisper large-v3`, `large-v3-turbo`, `parakeet-tdt-0.6b-v3`, `distil-whisper-large-v3-ptbr`.
**Atenção:** chame `unload()` entre modelos ou a VRAM estoura.
**Aceite:** tabela WER × velocidade em `bench/RESULTADOS.md` e recomendação de padrão. **Só aqui o padrão pode mudar.**

---

## Fase 5 — Lote e robustez

### 5.1 Cache por hash — **Aceite:** segunda execução do mesmo arquivo é quase instantânea; `--force` reprocessa.
### 5.2 Processamento de pasta — **Aceite:** pasta com 20 clipes conclui; um clipe corrompido não derruba o lote (G6).
### 5.3 Retomada — **Aceite:** Ctrl+C na metade e reexecução continua de onde parou.
### 5.4 Progresso e relatório — **Aceite:** saída como no doc 05; código de saída `2` em falha parcial.
### 5.5 Suíte de testes — **Aceite:** `pytest` passa; testes de unidade não exigem GPU.
### 5.6 Validar metas — **Aceite:** G1–G7 medidas e registradas em `documentacao/RESULTADOS.md`.

---

## Fase 6 — Opcionais (só sob demanda)

### 6.1 Alinhamento e diarização (WhisperX)
Flags `--align` e `--diarize`. Modelo pt candidato: `jonatasgrosman/wav2vec2-large-xlsr-53-portuguese`.
Diarização exige token do Hugging Face e aceite dos termos do pyannote.

### 6.2 Integração com o Premiere Pro
Há um **servidor MCP do Premiere Pro ativo nesta máquina**, com ferramentas como `create_caption_track`,
`add_marker` e `import_media`. Dá para injetar as legendas direto na timeline em vez de importar SRT
na mão. Levantar viabilidade antes de prometer.

### 6.3 Ideias fora de escopo da v1
Watch folder, GUI, exportação de resumo por LLM local, detecção de capítulos.

---

## Regras para o executor

1. **Nada de mock em caminho crítico.** Se não há `.braw` de amostra, pare e peça — não invente um substituto.
2. **Não mude os padrões anti-alucinação** (`condition_on_previous_text=False`, `vad_filter=True`) sem medir. Eles estão ali por causa de falha documentada em produção.
3. **Não use `compute_type="int8"` nesta GPU.** Ver doc 09.
4. **Commite ao fim de cada fase**, com as metas verificadas na mensagem.
5. **Documente desvios.** Se a realidade contrariar o plano, atualize o doc correspondente — não deixe a documentação mentir.
6. **Meça antes de otimizar.** As metas de velocidade são alvos, não pré-condições.
