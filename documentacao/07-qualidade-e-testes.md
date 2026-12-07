# 07 — Qualidade e testes

## Como medir WER em pt-BR sem se enganar

WER cru pune diferenças que não importam (maiúsculas, vírgulas, "10" vs "dez"). Normalize os dois
lados antes de comparar:

1. Minúsculas
2. Remover pontuação, **exceto** apóstrofos internos ("d'água")
3. Normalizar números por extenso → dígitos (`vinte e três` → `23`)
4. Expandir abreviações comuns (`Dr.` → `doutor`)
5. **Manter acentos.** Em pt-BR o acento é semântico: "e"/"é", "esta"/"está", "por"/"pôr". Remover
   acento esconde erro real do modelo.
6. Colapsar espaços em branco

Reporte **WER e CER**. Em pt-BR o CER separa "errou a palavra toda" de "errou a concordância".

Bibliotecas: `jiwer` para WER/CER, e a normalização pt-BR precisa ser escrita à mão — o normalizador
padrão do Whisper é feito para inglês.

## Anti-alucinação: cascata de filtros

Aplicar em ordem, do mais barato ao mais caro.

### Filtro 1 — VAD (preventivo)
Já resolve a maior parte. O silêncio nunca chega ao decoder. Ver doc 03.

### Filtro 2 — métricas do próprio modelo
```python
if segment.compression_ratio > 2.4:  # texto repetitivo demais
    drop()
if segment.avg_logprob < -1.0:  # modelo com baixa confiança
    drop()
if segment.no_speech_prob > 0.6:  # provavelmente não é fala
    drop()
```
Limiares configuráveis. Estes são pontos de partida razoáveis, e devem ser calibrados no áudio real
do usuário na Fase 4.

### Filtro 3 — repetição de n-gramas
Detecta o modo de falha clássico: mesma frase repetida em loop. Se um n-grama (n≥3) se repete mais de
3 vezes seguidas dentro de um segmento, ou o mesmo segmento se repete em janelas consecutivas,
descarte ou colapse para uma ocorrência.

### Filtro 4 — blacklist pt-BR
O Whisper aprendeu créditos de legendagem de dados da internet e os cospe em trechos silenciosos.
Lista configurável em `blacklist_ptbr.txt`, com correspondência por similaridade (não exata — as
variantes mudam):

```
legendas pela comunidade amara.org
legendado pela comunidade amara.org
inscreva-se no canal
até o próximo vídeo
obrigado por assistir
♪
[música]
```

⚠️ **Só descarte um segmento da blacklist se ele estiver isolado** (cercado de silêncio ou no
começo/fim). Alguém pode legitimamente dizer "obrigado por assistir" no meio da fala.

### Filtro 5 — sanidade temporal
Segmento com duração ≤ 0 ou fora dos limites do áudio: descarte. Sobreposições: corrija.

## Regras de legenda (padrões pt-BR)

| Regra | Valor | Motivo |
|---|---|---|
| Caracteres por linha | 42 | Padrão da indústria (Netflix e afins) |
| Linhas por legenda | 2 | Mais que isso cobre a imagem |
| Caracteres por segundo | 17 | Velocidade confortável de leitura |
| Duração mínima | 0,833 s (5/6) | Abaixo disso o olho não registra |
| Duração máxima | 7 s | Acima disso o espectador relê |
| Intervalo mínimo | 2 quadros | Evita legenda "grudada" |

**Onde quebrar linha, em ordem de preferência:**
1. Em pontuação forte (`.`, `?`, `!`)
2. Em pontuação fraca (`,`, `;`, `:`)
3. Antes de conjunção (`e`, `mas`, `porque`, `que`)
4. Depois de sintagma nominal completo
5. **Nunca** separe artigo do substantivo, preposição do complemento, ou quebre nome próprio composto

Use os timestamps por palavra para posicionar os cortes com precisão — é exatamente para isso que
`word_timestamps=True` existe.

## Suíte de testes

### Unidade (sem GPU, roda em CI)
- `probe`: parsing de saídas de `ffprobe` fixadas em arquivo
- `segment`: regras de CPS/CPL contra casos conhecidos
- `hallucination`: cada filtro isolado, com segmentos sintéticos
- `glossary`: aplicação de regras `->`, truncamento em 224 tokens
- `outputs`: formatação de SRT/VTT (cuidado com o formato de tempo `HH:MM:SS,mmm`)
- `models`: ida e volta de serialização

### Integração (exige FFmpeg)
- Extração de `.braw`, `.mov`, `.mp4`, `.wav`
- Arquivo sem trilha de áudio → erro claro
- Multi-trilha → seleção e downmix

### Ponta a ponta (exige GPU)
- `.braw` → SRT, comparado a um SRT esperado com tolerância
- Silêncio de 60 s → zero segmento (**G4**)
- Lote de 5 clipes, um deles corrompido → 4 ok, 1 falha reportada

### Fixtures necessárias em `entrada/`
| Arquivo | Para quê | Origem |
|---|---|---|
| `clipe_curto.braw` | caminho feliz | ⚠️ **pedir ao usuário** |
| `sem_audio.braw` | erro claro | ⚠️ pedir ao usuário |
| `multi_track.braw` | seleção de trilha | ⚠️ pedir ao usuário |
| `silencio_60s.wav` | teste G4 | gerar com FFmpeg |
| `fala_1min.wav` | testes rápidos | gravar ou extrair |

`silencio_60s.wav` pode ser gerado:
```bash
ffmpeg -f lavfi -i anullsrc=r=16000:cl=mono -t 60 entrada/silencio_60s.wav
```

## Checklist de validação final (Fase 5.6)

Registrar resultados medidos em `documentacao/RESULTADOS.md`:

- [ ] **G1** `.braw` transcrito sem intervenção manual
- [ ] **G2** ≥ 30x tempo real — medido: _____
- [ ] **G3** WER ≤ 8% em áudio limpo — medido: _____
- [ ] **G4** Zero segmento em 60 s de silêncio
- [ ] **G5** Funciona com a rede desligada
- [ ] **G6** Lote de 20 clipes conclui, com retomada
- [ ] **G7** Timecode preservado corretamente
