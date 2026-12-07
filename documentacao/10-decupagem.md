# 10 — Folha de decupagem

## O problema

Decupar 6K RAW é caro por um motivo simples de aritmética:

| | |
|---|---|
| Taxa do BRAW 6K30 | ~68 MB/s |
| **1 hora de captação** | **~241 GB** |
| Captação de teste real (4 clipes) | **90 GB para 19min37s** |

Revisar isso por streaming de nuvem trava. Baixar tudo é inviável. E o FFmpeg **não decodifica**
o vídeo BRAW — o codec é proprietário (aparece como `codec_name=unknown`, tag `brvm` ou `brlt`).

## O que existe dentro do arquivo

Inspeção de um `.braw` real (5 streams):

| # | Tag | Tipo | Aproveitável? |
|---|---|---|---|
| 0 | `brvm` / `brlt` | vídeo Blackmagic RAW | ❌ proprietário |
| 1 | `tmcd` | timecode | ✅ |
| 2, 3 | `mebx` | metadados por frame (166 mil entradas) | — |
| 4 | `in24` | PCM 24-bit 48 kHz | ✅ |

**Não há trilha de preview nem thumbnail embutida.** Foi verificado, não presumido. Para imagem,
só via Resolve ou SDK da Blackmagic.

## O que salva o projeto: os metadados do cabeçalho

A câmera grava, dentro do arquivo, um bloco de metadados de produção que o `ffprobe` lê **sem tocar
nos gigabytes de vídeo**:

```
clip_number  reel_name  scene  take  good_take  shot_type
camera_type  camera_number  camera_operator  lens_type
environment  day_night  date_recorded  location
braw_compression_ratio  analog_gain  timecode
production_name  director
```

**Medido: 90 GB indexados em 0,2 segundos.** O custo é por arquivo, não por gigabyte.

## Arquitetura em três camadas de custo

O desenho central é que **cada camada funciona sozinha**. Falta de insumo degrada o resultado, nunca
quebra.

| Camada | Custo | Depende de | Se faltar |
|---|---|---|---|
| **1. Metadados** | ~50 ms/clipe | só o `ffprobe` | — sempre funciona |
| **2. Transcrição** | ~33x tempo real | trilha de áudio | anota "sem trilha de áudio" |
| **3. Miniaturas** | rápido | um **proxy** H.264 | anota "sem proxy" e segue |

Medição real (4 clipes, 90 GB, 19min37s):

- Só metadados: **0,2 s**
- Metadados + transcrição: **1min05s** (primeira vez), **7 s** com cache
- Miniaturas: instantâneas quando há proxy

## Por que as miniaturas saem do proxy

O FFmpeg não lê BRAW, mas lê H.264 sem problema. Então:

1. **Blackmagic Proxy Generator** (grátis, vem com o Resolve) gera os proxies por watch folder
2. `thumbnails.py` acha o proxy e extrai um frame a cada N segundos
3. A folha de decupagem exibe a tira de miniaturas com o timecode de cada uma

Busca do proxy, em ordem: `Proxy/` ao lado do clipe → `Proxy/` na pasta irmã → pastas passadas em
`--proxy-dir` → busca recursiva por `<nome-do-clipe>*`. Sufixos aceitos: `_proxy`, `_Proxy`, `_PROXY`.

Se o próprio arquivo for decodificável (`.mov`, `.mp4` comuns), as miniaturas saem dele direto, sem
proxy nenhum.

## A armadilha do `good_take`

A câmera grava `good_take: false` **por padrão**, quando o operador nunca aperta o botão de take bom.

Na captação de teste, os 4 clipes vinham com `false`. Exibir tudo como "descartado" em vermelho seria
informação falsa — e o filtro "só takes bons" esconderia a captação inteira.

**Regra adotada:** o campo só é considerado em uso se **algum** clipe estiver marcado como `true`.
Caso contrário, o selo e o filtro somem da interface. Travado por
`test_good_take_not_in_use_when_all_false`.

## A folha de decupagem

Uma página HTML por captação, offline, sem servidor:

- Cabeçalho com totais (clipes, duração, volume, cobertura de transcrição e imagem)
- Busca ao vivo sobre transcrição **e** metadados (cena, take, lente, câmera, ambiente)
- Filtros: só takes bons (quando aplicável), só com transcrição
- Por clipe: tira de miniaturas com timecode, metadados de produção, transcrição recolhível
- Clicar num timecode copia para a área de transferência
- Tecla `/` foca a busca

Miniaturas entram por **caminho relativo**, nunca base64: uma captação de 200 clipes viraria um HTML
de centenas de MB que o navegador não abre.

## Timecode absoluto

`timecode_at()` converte o offset em segundos para o timecode real do clipe, somando o timecode de
origem gravado pela câmera. É isso que permite ir do texto direto ao ponto na timeline.

```
Clipe começa em 05:28:17:24 · trecho aos 26,5 s → 05:28:44:12
```

## Comandos

```bash
braw-transcribe indexar "S:\captacao\dia_03"     # monta a folha
braw-transcribe indexar "..." --sem-transcricao  # só metadados, instantâneo
braw-transcribe indexar "..." --proxy-dir "D:\proxies"
braw-transcribe buscar "aquele lance do campeonato"
```

O índice fica em `saida/decupagem/indice.json` e alimenta o `buscar`.

## Limites conhecidos

- **Sem proxy não há imagem.** Não tem contorno sem o SDK da Blackmagic ou o Resolve.
- As miniaturas assumem que o proxy tem a **mesma duração** do original. Proxy cortado desalinha os
  timecodes das imagens (a transcrição não é afetada — ela vem do áudio do original).
- Os trechos da transcrição são os segmentos crus do ASR (parágrafos), não legendas de 42 caracteres.
  Isso é proposital: para ler e decupar, bloco é melhor que fragmento.
