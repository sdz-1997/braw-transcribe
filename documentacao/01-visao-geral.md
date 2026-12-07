# 01 — Visão geral

## Problema

Transcrever vídeo em português brasileiro hoje, para quem trabalha com câmeras Blackmagic, esbarra em
duas paredes ao mesmo tempo:

1. **Formato:** `.braw` é um codec proprietário. Praticamente nenhuma ferramenta de transcrição aceita
   o arquivo direto. O caminho usual é abrir o DaVinci Resolve, exportar um proxy ou um WAV, e só então
   transcrever — trabalho manual, lento e que não escala para lotes de clipes.
2. **Idioma e privacidade:** serviços de transcrição em nuvem cobram por minuto, exigem upload de
   material bruto (muitas vezes confidencial) e têm qualidade irregular em pt-BR — especialmente com
   nomes próprios, jargão técnico e sotaques regionais.

## Objetivo

Uma ferramenta de linha de comando que recebe um arquivo ou uma pasta e devolve transcrição e legendas
prontas em pt-BR, rodando inteiramente na máquina local, sem etapa manual no meio.

```bash
braw-transcribe run "S:\footage\entrevista_01.braw" --format srt,json
braw-transcribe run "S:\footage\dia_03\" --recursive --glossary termos.txt
```

## Objetivos mensuráveis

Toda meta abaixo é verificável e vira teste na Fase 5.

| # | Meta | Como medir | Alvo |
|---|---|---|---|
| G1 | Aceitar `.braw` sem intervenção manual | Rodar sobre `.braw` real | Transcreve sem erro |
| G2 | Velocidade | `duração_do_áudio / tempo_de_parede` | ≥ 30x tempo real |
| G3 | Qualidade pt-BR | WER contra gabarito humano de 10 min | ≤ 8% em áudio limpo |
| G4 | Zero alucinação em silêncio | 60 s de silêncio puro na entrada | 0 segmento emitido |
| G5 | Offline | Rodar com adaptador de rede desligado | Funciona (pós-download dos modelos) |
| G6 | Lote | Pasta com 20 clipes | Conclui, com retomada se interrompido |
| G7 | Timecode | Comparar TC da legenda com TC do clipe | Casa exatamente |

## Escopo

**Dentro:**

- Extração de áudio: `.braw`, `.mov`, `.mp4`, `.mxf`, `.mkv`, `.wav`, `.mp3`, `.m4a`
- Pré-processamento: mono 16 kHz, normalização de loudness, VAD (detecção de voz)
- Transcrição pt-BR com timestamps por palavra
- Diarização (identificação de "quem falou") — opcional, atrás de flag
- Pós-processamento: filtro anti-alucinação, glossário de termos, quebra de legenda por CPS/CPL
- Saídas: SRT, VTT, JSON, TXT, Markdown
- Processamento em lote com cache e retomada
- Preservação do timecode de origem

**Fora (não-escopo, explícito):**

- ❌ Decodificação de **vídeo** BRAW — o projeto só precisa do áudio. Não geramos proxies nem transcode de imagem.
- ❌ Interface gráfica. É CLI. Uma GUI pode vir depois, mas não faz parte deste plano.
- ❌ Tradução para outros idiomas. Transcrição pt-BR → texto pt-BR apenas.
- ❌ Edição de vídeo, corte automático, remoção de silêncio no timeline.
- ❌ Treino ou fine-tuning de modelo próprio. Usamos checkpoints públicos.
- ❌ Serviço web / API HTTP / fila de jobs. Se precisar, é outro projeto.
- ❌ Suporte a macOS e Linux na v1. O código não deve *impedir* portabilidade, mas o alvo testado é Windows 11.

## Não-objetivos disfarçados de objetivos

Vale dizer em voz alta, porque são armadilhas comuns:

- **Não buscamos WER 0%.** Áudio de campo com vento, música e fala sobreposta vai errar. A meta é
  "bom o suficiente para o editor corrigir rápido", não perfeição.
- **Não buscamos o modelo mais rápido do benchmark.** Buscamos o melhor equilíbrio *no áudio real
  deste usuário*. Por isso existe a fase de bake-off.
- **Não vamos abstrair prematuramente.** A interface plugável de ASR existe porque temos incerteza
  real e medida entre 3 candidatos — não por gosto arquitetural.

## Usuário e contexto de uso

Usuário único, técnico, em workstation Windows com RTX 5070 Ti. Trabalha com material de câmera
Blackmagic e tem o Adobe Premiere Pro no fluxo (há um servidor MCP do Premiere ativo nesta máquina —
ver Fase 6, integração opcional). Não há requisito de multiusuário, autenticação ou concorrência.
