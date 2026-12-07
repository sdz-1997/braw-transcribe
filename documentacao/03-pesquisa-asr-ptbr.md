# 03 — Pesquisa: qual engine de ASR para pt-BR

## A pergunta do usuário

> "utilizando a Whisper ou procure outra ferramenta que transcreve vídeos de maneira extremamente
> eficiente no idioma de pt-br"

Procurei. Existe algo mais rápido que o Whisper — mas ele tem uma ressalva séria justamente em pt-BR.

## Os candidatos

### 1. faster-whisper (CTranslate2) — **backend padrão**

Reimplementação do Whisper em CTranslate2. Mesmos pesos, mesma qualidade, ~4x mais rápido e com menos
VRAM que a implementação de referência.

- Modelos: `large-v3`, `large-v3-turbo`, `distil-large-v3`, e checkpoints customizados convertidos
- **VAD Silero embutido** — corta silêncio antes de chegar ao modelo (crítico contra alucinação)
- `BatchedInferencePipeline` — inferência em lote, drop-in replacement do `transcribe`
- Timestamps por palavra via `word_timestamps=True`
- Requer **CUDA 12 + cuDNN 9** nas versões atuais

**Por que é o padrão:** ecossistema maduro, pt-BR bem coberto, controles anti-alucinação de primeira
classe, e é a base sobre a qual o WhisperX roda. Menor risco.

### 2. NVIDIA Parakeet TDT 0.6B v3 — **o mais rápido, com uma pegadinha**

| Métrica | Valor |
|---|---|
| WER português (FLEURS) | **4.76%** |
| RTFx | **3.332** (vs. ~146 do Whisper large-v3) |
| Parâmetros | 600M |
| Licença | CC BY 4.0 |
| Idiomas | 25 europeus, incluindo português |
| Pontuação e maiúsculas | Sim, automáticas |
| Timestamps | Palavra, segmento e caractere |
| Áudio máximo | 24 min (full attention) / 3 h (local attention) |
| Framework | NeMo ou HF Transformers |

**A pegadinha, dita pela própria NVIDIA no model card:**

> "Performance differences may be partly attributed to Portuguese variant differences — our training
> data uses European Portuguese while most benchmarks use Brazilian Portuguese."

Traduzindo: aquele 4.76% foi medido em **português europeu**. Para pt-BR, o número real é
**desconhecido**. Sotaque, prosódia e léxico diferem o bastante para que isso importe de verdade.

Sendo honesto: pode ser excelente em pt-BR, ou pode degradar feio. Ninguém sabe sem medir. É rápido
demais para ser ignorado e incerto demais para ser adotado no escuro.

### 3. WhisperX — **camada de precisão sobre o faster-whisper**

Combina faster-whisper + wav2vec2 (alinhamento forçado) + pyannote 3.x (diarização).

- Timestamps por palavra bem mais precisos: **93,2% vs 85,4%** do Whisper puro em fala telefônica
- Diarização de falantes
- Até ~70x tempo real com inferência em lote

**Custo:** mais dependências, e o modelo de alinhamento pt precisa ser verificado (candidato conhecido:
`jonatasgrosman/wav2vec2-large-xlsr-53-portuguese`). O alinhamento também falha em números e símbolos.

**Papel no projeto:** ativado por flag (`--align`, `--diarize`), não no caminho padrão.

### 4. Modelos pt-BR fine-tuned — **para o glossário e casos específicos**

- `freds0/distil-whisper-large-v3-ptbr` — **8,221% WER** no Common Voice 16, treinado com CV16 + dataset privado
- `pierreguillou/whisper-medium-portuguese` — 6,579% WER no Common Voice 11
- `jlondonobo/whisper-medium-pt`
- `lgris/wav2vec2-large-xlsr-open-brazilian-portuguese-v2`

⚠️ **Cuidado ao ler esses números.** WER de Common Voice é áudio limpo de estúdio, frases curtas e
lidas. Não prevê desempenho em entrevista de campo com ruído. Servem como candidatos, não como
ranking definitivo.

### 5. whisper.cpp — **plano de contingência**

GGML/GGUF, roda bem em CPU, suporta CUDA e Vulkan. **Relevante como plano B específico:** se o inferno
de dependências do Blackwell (sm_120) travar o CTranslate2, o whisper.cpp contorna o problema inteiro
por não depender da stack Python/CUDA. Mais lento, mas funciona.

## Comparativo

| Engine | Velocidade | Qualidade pt-BR | Risco de setup | Papel |
|---|---|---|---|---|
| **faster-whisper large-v3** | Alta | Conhecida, boa | Médio (CUDA 12.8) | **Padrão** |
| **faster-whisper large-v3-turbo** | Muito alta | Boa, levemente abaixo | Médio | Modo rápido |
| **Parakeet TDT v3** | Extrema | **Incerta (pt-PT!)** | Alto (NeMo) | Candidato a medir |
| **WhisperX** | Alta | = faster-whisper | Alto (pyannote) | Alinhamento/diarização |
| **distil-whisper-ptbr** | Alta | Específica pt-BR | Baixo | Candidato a medir |
| **whisper.cpp** | Média | Conhecida, boa | **Baixo** | Contingência |

## ✅ Bake-off executado em 02/08/2026 — a suspeita se confirmou

| Backend | Modelo | WER pt-BR | Velocidade |
|---|---|---|---|
| **faster-whisper** | **large-v3** | **5,39%** | 83,1x |
| faster-whisper | large-v3-turbo | 7,68% | 177,5x |
| parakeet | tdt-0.6b-v3 | **12,28%** | 54,0x |

O Parakeet deu **2,6x mais erro** em pt-BR do que os 4,76% que a NVIDIA publica em português
europeu — exatamente o risco levantado abaixo. E foi o **mais lento** dos três, porque a
velocidade divulgada depende do caminho NeMo otimizado.

**`faster-whisper large-v3` fica como padrão.** Detalhes, comportamento por arquivo e ressalvas em
[11-bake-off.md](11-bake-off.md).

O texto abaixo é a análise original, mantida como registro do raciocínio.

---

## Decisão: interface plugável + bake-off obrigatório

Escolher no papel seria chute. A arquitetura define um `Protocol` chamado `ASRBackend`, e todo
candidato acima entra como implementação dele.

**Padrão da v1:** `faster-whisper` + `large-v3` + `compute_type=float16` + VAD Silero + `condition_on_previous_text=False`.
Escolha de menor risco, qualidade conhecida em pt-BR, e cabe folgado nos 16 GB da 5070 Ti.

**Fase 4 (bake-off):** rodar `faster-whisper large-v3`, `large-v3-turbo`, `parakeet-tdt-0.6b-v3` e
`distil-whisper-large-v3-ptbr` contra **10 minutos de áudio real transcrito à mão pelo usuário**, e
medir WER + velocidade. Aí sim trocar o padrão, com dado na mão.

Esse gabarito de 10 minutos é o ativo mais valioso do projeto. Sem ele, toda decisão de modelo é
opinião.

## Anti-alucinação: o problema real do Whisper em produção

Não é detalhe, é o **maior modo de falha em produção**. O decoder do Whisper continua gerando tokens
mesmo sem fala, produzindo texto plausível que nunca foi dito. Em silêncio e ruído, ele inventa frases
inteiras — normalmente repetidas.

Números medidos: o large-v3 produz **10.365 inserções sob mascaramento de sinal, com 35% de repetição**.

Pior: um segmento errado envenena o contexto de condicionamento das janelas seguintes, gerando loops.

Em pt-BR o sintoma clássico são créditos de legendagem fantasma — o modelo aprendeu isso de legendas
da internet e cospe em trechos silenciosos.

**Mitigações, todas obrigatórias na implementação:**

1. **VAD antes do modelo** — o conserto de nível de produção. Pré-segmente a fala e nunca mande
   silêncio ao decoder.
2. **`condition_on_previous_text=False`** — mitigação padrão. Impede o envenenamento em cascata.
3. **Usar fronteiras do VAD** em vez dos tokens de timestamp decodificados.
4. **Filtros pós-hoc** — `compression_ratio`, `avg_logprob`, `no_speech_prob`, detecção de n-grama repetido.
5. **Blacklist de frases-fantasma pt-BR** — configurável, ver [07-qualidade-e-testes](07-qualidade-e-testes.md).

## Fontes

- [nvidia/parakeet-tdt-0.6b-v3 — model card](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3)
- [SYSTRAN/faster-whisper](https://github.com/SYSTRAN/faster-whisper)
- [m-bain/whisperX](https://github.com/m-bain/whisperX)
- [freds0/distil-whisper-large-v3-ptbr](https://huggingface.co/freds0/distil-whisper-large-v3-ptbr)
- [pierreguillou/whisper-medium-portuguese](https://huggingface.co/pierreguillou/whisper-medium-portuguese)
- [WhisperX — paper (arXiv 2303.00747)](https://arxiv.org/pdf/2303.00747)
- [Investigation of Whisper ASR Hallucinations Induced by Non-Speech Audio](https://arxiv.org/pdf/2501.11378)
- [Calm-Whisper: Reduce Whisper Hallucination on Non-Speech](https://arxiv.org/html/2505.12969v1)
- [openai/whisper-large-v3 — discussão sobre alucinação/repetição](https://huggingface.co/openai/whisper-large-v3/discussions/19)
- [Whisper vs Parakeet TDT em 2026](https://snailtext.app/blog/whisper-vs-parakeet-tdt/)
