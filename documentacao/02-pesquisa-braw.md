# 02 — Pesquisa: como tirar áudio de um `.braw`

## A pergunta do usuário

> "que aceite os arquivos braw, existe isso?"

**Resposta curta: sim, e é bem mais simples do que parece.**

## O insight que muda tudo

Blackmagic RAW é um **codec de vídeo** proprietário. Mas o arquivo `.braw` é um **container MOV**, e a
trilha de áudio dentro dele é **PCM linear padrão** (`pcm_s24le`) — nada de proprietário.

Transcrição não precisa de um único pixel. Precisa só do áudio. Logo, o codec proprietário é
**irrelevante para este projeto**.

Confirmação independente vem do autor do `braw-decode`, ferramenta dedicada a decodificar BRAW, que
declara no README que o áudio é resolvido pelo próprio FFmpeg apontado ao `.braw` original:

> "This can be read directly by FFmpeg without conversion by using a `*.braw` file as an input and
> mapping its audio channel to the output."

E, no exemplo real de uso, ele passa o `.braw` cru como input do FFmpeg só para pegar o áudio
(`-map 0:a:0 -c:a copy`), enquanto o vídeo vem do decoder por pipe:

```bash
braw-decode -v -t 4 -c bgra sample.braw | ffmpeg -i sample.braw ... -map 1:v:0 -map 0:a:0 -c:a copy ...
```

O README também é explícito quanto ao escopo: *"braw-decode does nothing with audio at all as it is not
needed."* — porque o FFmpeg já dá conta.

## Os 4 caminhos avaliados

### ✅ Caminho A — FFmpeg direto **(ESCOLHIDO como padrão)**

```bash
ffmpeg -i clipe.braw -vn -ac 1 -ar 16000 -c:a pcm_s16le clipe.wav
```

| | |
|---|---|
| **Dependências** | FFmpeg apenas — já instalado nesta máquina (8.1) |
| **Plataformas** | Windows, macOS, Linux |
| **Licença** | Livre |
| **Velocidade** | Muito alta — é só demux, não há decodificação de vídeo |
| **Risco** | Se o `.braw` não tiver trilha de áudio embutida, não há o que extrair (mas aí nenhum método salva) |

`-vn` é essencial: instrui o FFmpeg a ignorar completamente os streams de vídeo, então ele nunca tenta
tocar no codec proprietário e nunca falha por não conhecê-lo.

### ⚠️ Caminho B — Blackmagic RAW SDK **(fallback, atrás de interface)**

O SDK oficial expõe a interface `IBlackmagicRawClipAudio`, com métodos confirmados na documentação:

- `GetAudioSampleCount` — total de amostras
- `GetAudioSamples(sampleFrameIndex, buffer, bufferSizeBytes, maxSampleCount, samplesRead, bytesRead)`
- acessórios de formato: sample rate, contagem de canais, bit depth

Ou seja, **é possível ler áudio sem decodificar um único frame de vídeo**. Existem bindings Python
(`anibali/pybraw`), embora o foco deles seja leitura de frames para tensores PyTorch — o suporte a
áudio precisaria ser verificado ou adicionado.

| | |
|---|---|
| **Dependências** | SDK C++ da Blackmagic (download gratuito, exige cadastro) |
| **Custo real** | Compilação, distribuição de DLL, binding ctypes/pybind |
| **Quando usar** | Somente se o Caminho A falhar em arquivos reais |

Custo/benefício ruim como padrão. Ótimo como rede de segurança.

### ❌ Caminho C — DaVinci Resolve por script **(descartado)**

Seria elegante: Resolve importa BRAW nativamente e poderia renderizar o WAV.

**Bloqueio fatal:** a API externa de scripting (`DaVinciResolveScript`) passou a ser **exclusiva do
Resolve Studio** (versão paga) a partir do **Resolve 19.1, novembro de 2024**. Na edição gratuita a
ponte simplesmente não aceita mais conexões, e a Blackmagic não sinalizou intenção de reverter.

Além disso, exigiria manter o Resolve instalado e aberto — dependência pesadíssima para o que é, no
fim, uma extração de PCM. **Descartado.**

### ❌ Caminho D — FFmpeg com patch de BRAW **(descartado)**

O projeto `adinbied/ffmpeg-braw` adiciona decodificação BRAW ao FFmpeg via um patch de engenharia
reversa de 2019. O próprio autor descreve como *"super hacky"*, e o resultado sai escuro e esverdeado,
exigindo curvas de gama customizadas para aproximar a ciência de cor.

A Blackmagic optou por não contribuir seu decoder ao FFmpeg, e a tentativa de decoder reverso foi
rejeitada no upstream.

Irrelevante aqui: **isso resolve vídeo, e não precisamos de vídeo.** Descartado.

## Decisão

```
Caminho A (FFmpeg -vn)  ──falhou?──>  Caminho B (BRAW SDK)  ──falhou?──>  erro claro ao usuário
     ↑ padrão                              ↑ opcional, só se necessário
```

Implementar atrás da interface `AudioExtractor` (ver [04-arquitetura](04-arquitetura.md)) para que a
troca seja um detalhe de configuração, não uma reescrita.

## ✅ Spike 0 — VALIDADO EM 02/08/2026

**Resultado: o Caminho A funciona. O SDK da Blackmagic não é necessário.**

Testado em `entrada/B008_04131947_C049.braw` (10,0 GB, 146,5 s):

```
ffprobe -v error -show_entries stream=index,codec_type,codec_name,sample_rate,channels,duration
```
```
index=0  codec_type=video  codec_name=unknown      ← codec proprietário, ignorado por -vn
index=1  codec_type=data   codec_name=unknown
index=2  codec_type=data   codec_name=unknown
index=3  codec_type=data   codec_name=unknown
index=4  codec_type=audio  codec_name=pcm_s24le  sample_rate=48000  channels=2  ← ✅
```

Extração (`-vn -ac 1 -ar 16000 -c:a pcm_s16le`): **exit 0 em 0,3 s** — ~490x tempo real, porque é
demux puro e o vídeo nunca é decodificado. O tamanho do arquivo (10 GB) é irrelevante.

WAV resultante: `pcm_s16le`, 16 kHz, mono, **146,500 s** (idêntico à origem), 2.344.000 amostras
(= 146,5 × 16000, exato), 4,7 MB.

Níveis: `mean_volume: -41.6 dB`, `max_volume: -16.4 dB` → há fala real (silêncio daria ≈ -91 dB),
porém **baixa**. Confirma que a etapa de `loudnorm` no pré-processamento é necessária, não opcional.

Observações que viram requisito:

- O vídeo aparece como `codec_name=unknown`. **Nunca remova o `-vn`** — sem ele o FFmpeg tenta tocar
  no stream proprietário e falha.
- Há **3 streams de dados** além do vídeo e do áudio. O `probe` deve selecionar o stream por
  `codec_type=audio`, e não por índice fixo.
- O áudio de origem é **estéreo 48 kHz 24-bit**. O downmix para mono 16 kHz é feito pelo FFmpeg em uma
  passada só.

### Como reproduzir

```bash
# 1. O que tem dentro do arquivo?
ffprobe -v error -show_streams -show_format "CAMINHO\PARA\clipe.braw"
```

Procure na saída por um stream com `codec_type=audio` e `codec_name=pcm_s24le` (ou similar).

```bash
# 2. Extrai de fato?
ffmpeg -v error -i "CAMINHO\PARA\clipe.braw" -vn -ac 1 -ar 16000 -c:a pcm_s16le teste.wav
```

**Critério de aceite:** `teste.wav` existe, tem duração igual à do clipe, e a fala é audível.

**Se falhar:** anote a mensagem de erro exata neste documento e vá para o Caminho B. Não improvise —
o plano B já está desenhado.

> **Nota para o executor:** não há arquivo `.braw` de amostra neste repositório. Peça um ao usuário e
> coloque em `entrada/`. Sem isso, o Spike 0 não pode rodar e a Fase 1 fica bloqueada.

## Detalhes que vão morder depois

- **Múltiplas trilhas de áudio.** Câmeras Blackmagic gravam 2+ canais (mic interno + XLR). Não assuma
  mono. Use `ffprobe` para descobrir e exponha `--audio-track` na CLI. Padrão sensato: fazer downmix
  de todos os canais para mono, mas permitir escolher uma trilha específica.
- **Timecode.** BRAW carrega timecode de origem nos metadados. Editores dependem disso para conformar
  legendas na timeline. Extraia com `ffprobe -show_entries format_tags=timecode` e propague até o SRT
  (ver G7 em [01-visao-geral](01-visao-geral.md)).
- **Áudio duplo-sistema.** Em muitas produções o áudio bom está em um gravador externo, não na câmera.
  A CLI deve aceitar `--audio-from outro_arquivo.wav` para transcrever um WAV externo mantendo o nome
  e o timecode do clipe de vídeo.
- **Clipes sem áudio.** Alguns `.braw` simplesmente não têm trilha. Detecte no `probe` e falhe com
  mensagem clara ("clipe não possui trilha de áudio"), não com stack trace do FFmpeg.
- **Spanned clips.** Gravações longas são divididas em múltiplos arquivos (`_1`, `_2`...). Fora do
  escopo da v1, mas anote: pode confundir processamento em lote.

## Fontes

- [braw-decode — ReadMe (AkBKukU)](https://github.com/AkBKukU/braw-decode/blob/master/ReadMe.md)
- [braw-decode — repositório](https://github.com/AkBKukU/braw-decode)
- [Blackmagic RAW SDK — Developer Manual (PDF)](https://documents.blackmagicdesign.com/DeveloperManuals/BlackmagicRAW-SDK.pdf)
- [Blackmagic RAW — portal do desenvolvedor](https://www.blackmagicdesign.com/developer/products/braw)
- [pybraw — bindings Python do SDK](https://github.com/anibali/pybraw)
- [ffmpeg-braw — patch de decodificação (descartado)](https://github.com/adinbied/ffmpeg-braw)
- [Fórum Blackmagic — scripting na versão gratuita](https://forum.blackmagicdesign.com/viewtopic.php?f=21&t=113252)
- [Resolve free e o fim da API externa (2026)](https://pulseedit.com/davinci-resolve-19-scripting-api-fix.html)
