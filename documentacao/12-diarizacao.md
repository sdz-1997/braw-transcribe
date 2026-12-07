# 12 — Diarização: separar quem fala

**Estado: funcionando, medido no material real.** Desligado por padrão.

Diarização responde "quem falou aqui". No material do usuário — entrevista e gravação de CTA
com deixa por voz — é o que transforma um texto corrido ambíguo em roteiro utilizável.

## Por que era necessário

O áudio da câmera é **dual mono**: os dois canais são bit a bit idênticos.

```
correlacao L/R = 1.0000
RMS da diferenca (L-R) = -240 dBFS
identicos? True
```

Medido em 150 s do `C021_07250322_C230.braw`. Não existe caminho barato: um microfone só,
copiado nos dois lados. Se fosse lapela num canal e boom no outro, bastaria `pan` no FFmpeg.

E o problema que isso cria fica claro na transcrição sem diarização:

```
"Comunidades virarem torcidas."          →  "Comunidades virarem torcidas."
"O troféu reconhece um momento."         →  "O troféu reconhece um momento."
"Qual momento do torneio marcou a história?" →  "Qual momento do torneio marcou a história?"
```

A direção fala a deixa, o apresentador repete para a câmera. **Cada frase aparece duas vezes**
e não há como saber qual é a deixa e qual é o take bom.

## Por que sherpa-onnx e não pyannote.audio

O pyannote é a referência da área, mas exige `torchaudio` e modelos com termo de aceite na
HuggingFace. Instalar `torchaudio` arriscaria o `torch 2.11+cu128` que sustenta o suporte a
Blackwell (sm_120) — o mesmo risco que fez o bench do FLEURS evitar o `torchcodec`
([doc 11](11-bake-off.md)).

O `sherpa-onnx` roda no `onnxruntime` **que já estava instalado** e distribui os modelos do
próprio pyannote convertidos para ONNX, sem token e sem gating. Custo de instalação medido:

```
+ sherpa-onnx==1.13.5
+ sherpa-onnx-core==1.13.5
```

Dois pacotes. Zero mudança em `torch`, `numpy` ou `ctranslate2`.

## Escolha do modelo de voz — medida, não escolhida por catálogo

Testados no trecho de CTA, onde a alternância correta é conhecida (a deixa e a repetição são
obrigatoriamente pessoas diferentes):

| Modelo | Tamanho | Resultado |
|---|---|---|
| **`3dspeaker_campplus_zh_en`** | 28 MB | **separa as duas vozes** |
| `wespeaker_voxceleb_CAM++_LM` | 29 MB | colapsa tudo num locutor só |
| `3dspeaker_eres2netv2` | 71 MB | colapsa tudo num locutor só |

Os dois "mais fortes" falharam. Microfone de câmera capta a sala inteira, e modelos treinados
em áudio de perto perdem a diferença de timbre nessa condição. **O ranking publicado em
benchmark não previu este resultado** — se um dia trocar o modelo, refaça a medição.

Total em disco: **33 MB** (7 de segmentação + 28 de voz).

## Threads: mais é pior

Medido nesta máquina (24 núcleos), 110 s de áudio:

| Threads | Tempo | Velocidade |
|---|---|---|
| 1 | 24,3 s | 4,5x |
| 2 | 18,6 s | 5,9x |
| **4** | **13,1 s** | **8,4x** |
| 8 | 13,0 s | 8,5x |
| 12 | 30,2 s | 3,6x |
| 16 | 44,8 s | 2,5x |

O grafo é pequeno e a partir de 8 threads o tempo vai todo para sincronização. **Usar "todos
os núcleos" deixaria 3,4x mais lento que o padrão.** Daí `num_threads = 4`.

## O erro de fronteira, e a correção que não funcionou

O modelo acerta *quem* fala e erra *onde* a troca acontece, por uma ou duas palavras:

```
[B] E os esportes conquistarem seu espaço na nossa
[A] cultura. O                                       ← "cultura" é do B
[B] troféu reconhece um momento. O                   ← esse "O" é do A
```

**Primeira tentativa: encaixar na pausa.** Troca de locutor acontece no silêncio, então
empurrei a fronteira para a maior pausa próxima. A métrica melhorou (77,6% → 86,1% das trocas
caindo em pausa) e **o texto piorou** — consertou dois casos e quebrou um terceiro.

O motivo está no material: nessa gravação o apresentador emenda a repetição da deixa **sem
pausa nenhuma**. "Encaixar na pausa" é um proxy que não vale aqui.

**O que funcionou: encaixar no fim de frase.** Toda troca cai numa fronteira de frase, e o
Whisper já entrega a pontuação. O critério final pontua cada posição por `fim de frase` (peso
2) mais `duração do silêncio` (até 1), e só move a fronteira se houver ganho claro.

Resultado no mesmo trecho:

| Antes | Depois |
|---|---|
| `[A] ...esse prêmio aí. Do` / `[B] cenário feminino...` | `[B] Do cenário feminino inclusivo, qual...` |
| `[B] ...na nossa` / `[A] cultura. O` | `[B] E os esportes conquistarem seu espaço na nossa cultura.` |
| `[A] Eu vou` / `[B] parando nas vírgulas.` | `[A] Eu vou parando nas vírgulas.` |

Sobraram 2 erros em ~20 turnos na janela examinada — cerca de **90% dos turnos corretos**. Um
deles é o modelo errando a voz mesmo, sem conserto em pós-processamento.

> **Cuidado ao reotimizar:** `boundary_quality()` mede exatamente o que a correção otimiza.
> Ela serve para detectar regressão, **não** para provar qualidade. Julgue lendo o texto.

## Identidade entre clipes

Os índices que saem do agrupamento são **arbitrários por clipe**: "Locutor 1" do clipe A não
seria a mesma pessoa que "Locutor 1" do clipe B. Numa folha de decupagem que cobre a captação
inteira, um filtro por voz com rótulo local **mentiria**.

`GlobalSpeakers` resolve isso: extrai uma assinatura de 192 dimensões por locutor (dos trechos
mais longos que ele falou, até 30 s) e reconhece a mesma voz nos clipes seguintes.

**O limiar foi medido.** Matriz de semelhança entre os 8 locutores de 4 clipes reais:

```
        C234:0  C234:1  C230:0  C230:1  C229:0  C229:1  C235:0  C235:1
C234:0   1.000   0.361   0.149   0.500   0.884   0.182   0.299   0.897
C234:1   0.361   1.000   0.163   0.225   0.280   0.240   0.865   0.418
C229:0   0.884   0.280   0.168   0.536   1.000   0.182   0.219   0.854
C235:1   0.897   0.418   0.194   0.562   0.854   0.212   0.353   1.000
```

- **Mesma pessoa:** 0,854 a 0,897 — o diretor, reconhecido em 3 clipes diferentes
- **Pessoas distintas:** 0,115 a 0,562
- **Nada entre 0,562 e 0,854**

O limiar mora nesse vão: `match_threshold = 0.7`. O padrão anterior, 0,5, ficava encostado em
pares de 0,500 e 0,562 — a decisão virava cara ou coroa.

## Como usar

```bash
braw-transcribe models --baixar-diarizacao          # uma vez, ~33 MB
braw-transcribe indexar "S:\captacao" --locutores 2
braw-transcribe run "clipe.braw" --locutores 2 --nomes "Direcao,Convidado"
```

`--locutores` liga a diarização sozinho. **Informar quantas pessoas falam muda de figura:** o
agrupamento automático estilhaça nesse material (14 a 16 locutores num clipe de duas vozes),
porque o microfone da câmera capta a sala inteira.

Onde aparece:

| Saída | Comportamento |
|---|---|
| `.txt` | vira roteiro — `Direcao: ...` / `Convidado: ...` |
| `.md` | blocos por locutor, com timecode |
| `.json` | campo `speaker` por segmento |
| `.srt` / `.vtt` | **sem prefixo por padrão** — legenda vai queimada na tela |
| HTML | etiqueta em cada linha + filtro "todas as vozes" |

Para prefixar a legenda, `speaker_in_subtitles = true` no `config.toml`.

## Limites conhecidos

- **~5x mais lento que a transcrição.** 8,4x tempo real contra 33x. Roda em CPU; a GPU está
  ocupada com o Whisper.
- **`--locutores N` força N grupos.** Num clipe onde só uma pessoa fala, `--locutores 2`
  parte essa pessoa em duas. Use o automático (`-1`) em material misto.
- **Sobreposição de fala não é tratada.** Quando duas pessoas falam juntas, o trecho vai para
  uma delas só.
- **Interjeições curtas e distantes** ("aham", "isso") escapam.
- O modelo de voz foi treinado em zh/en. Funciona em pt-BR porque timbre não depende de
  idioma, mas não há garantia publicada para português.

## Onde está no código

| Arquivo | O quê |
|---|---|
| `diarize.py` | modelo, assinaturas, casamento com o texto, identidade global |
| `config.py` | `DiarizeConfig` |
| `pipeline.py` | etapa opcional depois do ASR, com cache próprio |
| `indexer.py` | `GlobalSpeakers` da captação inteira |
| `report.py` | etiqueta e filtro no HTML |
| `tests/test_diarize.py` | 13 testes, nenhum carrega modelo |

**O cache da diarização fica FORA da `cache_key` do pipeline.** Diarização não altera a
transcrição; misturar as duas faria ligar o recurso re-transcrever a captação inteira.
