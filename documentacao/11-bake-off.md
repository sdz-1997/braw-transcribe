# 11 — Bake-off: qual modelo transcreve melhor em pt-BR

**Executado em 02/08/2026. Fase 4 concluída.**

## Resultado

Medido em **23,6 min de áudio pt-BR** com gabarito humano (FLEURS pt_br, 100 frases),
RTX 5070 Ti, `float16`:

| Backend | Modelo | WER | CER | Velocidade | Tempo total |
|---|---|---|---|---|---|
| **faster-whisper** | **large-v3** | **5,39%** | **2,73%** | 83,1x | 17,1 s |
| faster-whisper | large-v3-turbo | 7,68% | 4,78% | **177,5x** | 8,0 s |
| parakeet | nvidia/parakeet-tdt-0.6b-v3 | 12,28% | 8,35% | 54,0x | 26,2 s |

**Decisão: `faster-whisper large-v3` continua o padrão.** Bate a meta G3 (WER ≤ 8%) com folga
e ganha em qualidade por margem larga.

## A hipótese do português europeu se confirmou

O [doc 03](03-pesquisa-asr-ptbr.md) alertava que a NVIDIA declara, no próprio model card, que o
treino em português do Parakeet usou **português europeu**, e que o 4,76% de WER publicado é em
pt-PT. Era a incerteza que motivou o bake-off inteiro.

**Medido em pt-BR: 12,28% de WER — 2,6x pior que o número publicado.**

E o suposto trunfo dele também não se sustentou aqui: foi o **mais lento** dos três (54x contra
83x do large-v3). A velocidade extrema divulgada pela NVIDIA vem do caminho NeMo otimizado; pelo
`transformers` não há o lote que o faster-whisper usa.

O Parakeet fica no projeto como backend selecionável, mas **não é recomendado para pt-BR**.

## Por dentro dos números

Média esconde comportamento. O detalhe por arquivo:

| Arquivo | large-v3 | turbo | parakeet |
|---|---|---|---|
| fleurs_ptbr_01 | 5,11% | 5,11% | 7,48% |
| fleurs_ptbr_02 | 3,51% | 3,30% | 7,01% |
| fleurs_ptbr_03 | 10,07% | **20,84%** | 9,84% |
| fleurs_ptbr_04 | 4,11% | 4,49% | 5,61% |
| fleurs_ptbr_05 | 4,14% | 4,68% | **31,47%** |

Dois padrões importam:

- **O `turbo` desaba no material difícil.** No arquivo 03 ele dobra o erro do large-v3 (20,8% contra
  10,1%). Em áudio fácil os dois empatam. Ou seja: o turbo é 2,1x mais rápido e equivalente
  **enquanto o áudio coopera** — e é justamente no trecho difícil que você precisa da transcrição.
- **O Parakeet tem colapso pontual.** 31,47% num arquivo isolado, contra 5–10% nos outros. Falha
  instável é pior que erro constante: você não sabe em qual clipe não confiar.

## Quando usar o `turbo`

Vale para varrer material bruto rápido, onde o texto serve só para localizar trecho, e não vira
legenda. Nesse caso a folha de decupagem se paga em metade do tempo:

```bash
braw-transcribe indexar "S:\captacao" --model large-v3-turbo
```

Para legenda que vai ao ar, use o padrão.

## Ressalvas honestas

1. **FLEURS é áudio de estúdio com frases lidas.** Não prevê desempenho em entrevista de campo com
   ruído, sobreposição de fala e mic distante. Os 5,39% valem para áudio limpo; em campo, espere
   bem mais. A meta G3 sempre foi definida para áudio limpo.
2. **Este é o plano B documentado** ([doc 08](08-riscos.md), R5). O gabarito ideal continua sendo
   10 min do material real do usuário — ver
   [`programa/bench/COMO-FAZER-O-GABARITO.md`](../programa/bench/COMO-FAZER-O-GABARITO.md). Com ele,
   basta rodar `run_bench.py` de novo: o script pega qualquer par `.wav`/`.txt` em `bench/reference/`.
3. **O Parakeet aqui não devolve timestamps.** Com `transformers` 5.15, pedir
   `return_timestamps` estoura no tokenizer (`TypeError: string indices must be integers`). O backend
   detecta e cai para texto puro, dividindo em frases com **tempo estimado por proporção de
   caracteres**. Serve para medir WER e para busca; **não serve para legenda quadro a quadro.**

## Como reproduzir

```bash
uv run python bench/preparar_fleurs.py --frases 100 --por-arquivo 20
uv run python bench/run_bench.py
```

O primeiro baixa e monta os pares `.wav`/`.txt`; o segundo mede e grava `bench/RESULTADOS.md`.

A normalização pt-BR do WER está em [`bench/normalize_ptbr.py`](../programa/bench/normalize_ptbr.py)
e **preserva acentos** de propósito: em português o acento é semântico ("esta"/"está"), e removê-lo
esconderia erro real do modelo.
