# braw-transcribe

Pipeline **100% local** de transcrição de vídeo em **pt-BR**, com suporte nativo a arquivos **Blackmagic RAW (`.braw`)**.

> **Status: FUNCIONANDO ponta a ponta.** Fases 0–3 e 5 (parcial) concluídas em 02/08/2026.
> `.braw` → SRT/VTT/JSON/TXT/MD a **33,2x** tempo real. 33 testes passando.
> Metas medidas em [`documentacao/RESULTADOS.md`](RESULTADOS.md) · roteiro em [`documentacao/06-plano-execucao.md`](06-plano-execucao.md).
>
> **Pendente:** Fase 4 (bake-off de modelos) — bloqueada pelo gabarito humano,
> ver [`programa/bench/COMO-FAZER-O-GABARITO.md`](../programa/bench/COMO-FAZER-O-GABARITO.md).

> **Este documento é a visão técnica do projeto.**
> Para *usar* a ferramenta, veja o [`LEIA-ME.md`](../LEIA-ME.md) na raiz.

## Uso resumido

```bash
braw-transcribe doctor                      # valida o ambiente
braw-transcribe probe clipe.braw            # tem áudio? qual timecode?
braw-transcribe run clipe.braw -f srt,json  # transcreve
braw-transcribe run pasta/ --recursive      # lote
```

Saídas vão para `saida\legendas\` e `saida\transcricoes\` (definido em `config.toml`), ou para onde
você mandar com `-o pasta`. O `.braw` nunca é modificado.

---

## Resumo em 30 segundos

| | |
|---|---|
| **Entrada** | `.braw`, `.mov`, `.mp4`, `.mxf`, `.wav` — arquivo único ou pasta inteira |
| **Saída** | `.srt`, `.vtt`, `.json` (word-level), `.txt`, `.md`, marcadores para Premiere |
| **Idioma** | pt-BR (com glossário customizável de termos/nomes próprios) |
| **Rede** | Nenhuma. Tudo roda offline após o download inicial dos modelos |
| **Hardware alvo** | RTX 5070 Ti (16 GB) + i7-13700F + 32 GB RAM — já validado |
| **Meta de velocidade** | ≥ 30x tempo real (1 h de vídeo em ≤ 2 min) |
| **Meta de qualidade** | WER ≤ 8% em áudio limpo pt-BR |

---

## As duas descobertas que definem o projeto

### 1. `.braw` NÃO precisa do SDK da Blackmagic para dar áudio

Arquivos Blackmagic RAW usam **container MOV** com uma trilha de áudio **PCM padrão (`pcm_s24le`)**. O
codec proprietário afeta apenas o **vídeo**. Como a transcrição só precisa do áudio, o FFmpeg resolve
sozinho:

```bash
ffmpeg -i clipe.braw -vn -ac 1 -ar 16000 -c:a pcm_s16le saida.wav
```

Isso elimina a dependência mais pesada do projeto (SDK C++ com registro obrigatório). O plano mantém
o SDK como **caminho B**, atrás de uma interface, caso algum arquivo real não coopere.

**Esta hipótese ainda não foi testada em um `.braw` de verdade** — validar isso é a primeira tarefa da
implementação (Spike 0, ~10 min). Ver [`documentacao/02-pesquisa-braw.md`](02-pesquisa-braw.md).

### 2. Não existe "o melhor" ASR pt-BR — existe um bake-off

O concorrente mais rápido (NVIDIA Parakeet TDT v3, RTFx ~3300) foi treinado em **português europeu**,
não brasileiro. O mais consolidado (Whisper large-v3 via faster-whisper) é mais lento porém tem
ecossistema maduro em pt-BR. A decisão certa não é escolher no papel: o plano define uma **interface
plugável de backend** e um **harness de benchmark** que mede WER no *seu* áudio real.
Ver [`documentacao/03-pesquisa-asr-ptbr.md`](03-pesquisa-asr-ptbr.md).

---

## Índice da documentação

| Doc | Conteúdo |
|---|---|
| [01 — Visão geral](01-visao-geral.md) | Problema, objetivos, escopo e **não-escopo** |
| [02 — Pesquisa: BRAW](02-pesquisa-braw.md) | Como extrair áudio de `.braw`, 4 caminhos avaliados, decisão |
| [03 — Pesquisa: ASR pt-BR](03-pesquisa-asr-ptbr.md) | Comparativo de engines, números reais, estratégia de escolha |
| [04 — Arquitetura](04-arquitetura.md) | Módulos, fluxo de dados, modelo de dados, cache |
| [05 — CLI e configuração](05-cli-e-config.md) | Contrato de interface, flags, TOML |
| [06 — Plano de execução](06-plano-execucao.md) | **Comece aqui.** 6 fases, tarefas atômicas, critérios de aceite |
| [07 — Qualidade e testes](07-qualidade-e-testes.md) | WER, anti-alucinação, regras de legenda, suíte de testes |
| [08 — Riscos](08-riscos.md) | Riscos técnicos com mitigação e gatilho de plano B |
| [09 — Ambiente Windows](09-ambiente-windows.md) | Setup exato desta máquina, armadilhas do Blackwell/sm_120 |
| [10 — Folha de decupagem](10-decupagem.md) | Índice da captação: metadados, miniaturas por proxy, busca |
| [11 — Bake-off](11-bake-off.md) | Qual modelo transcreve melhor em pt-BR, medido |
| [**RESULTADOS**](RESULTADOS.md) | **O que foi medido de fato**, bugs encontrados, desvios do plano |
| [CLAUDE.md](../CLAUDE.md) | Instruções para quem for mexer no código |

---

## Pré-requisitos desta máquina — todos resolvidos

Três bloqueios identificados no planejamento, com solução em
[`09-ambiente-windows.md`](09-ambiente-windows.md):

1. ✅ **Python 3.14.4 era novo demais** — PyTorch/CTranslate2 não têm wheels. Resolvido com `uv` + Python 3.12.13.
2. ✅ **RTX 5070 Ti é Blackwell (sm_120)** — resolvido com CTranslate2 4.8.1, PyTorch 2.11.0+cu128 e `compute_type="float16"`.
3. ⚠️ **FFmpeg segue solto em `~/Downloads`** — funciona, mas o `doctor` avisa. Dá para fixar o caminho em `[tools]` no `config.toml`.
