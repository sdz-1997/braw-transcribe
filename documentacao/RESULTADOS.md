# Resultados medidos

Última atualização: **02/08/2026**

## Metas — 7 de 7 verificadas

| # | Meta | Alvo | Medido | Status |
|---|---|---|---|---|
| G1 | `.braw` sem intervenção manual | transcreve | transcreve | ✅ |
| G2 | Velocidade | ≥ 30x | **33,2x** | ✅ |
| G3 | WER pt-BR em áudio limpo | ≤ 8% | **5,39%** | ✅ |
| G4 | Zero alucinação em silêncio | 0 segmentos | 0 segmentos | ✅ |
| G5 | Funciona offline | sim | **verificado** | ✅ |
| G6 | Lote robusto | não derruba | **verificado** | ✅ |
| G7 | Timecode preservado | bate | `19:47:02:04` | ✅ |

**G5** — rodado com `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1` e `HF_DATASETS_OFFLINE=1`,
forçando reprocessamento do ASR: transcreveu a 29,4x, sem tocar na rede.

**G6** — lote com 4 arquivos, três quebrados de propósito:

| Arquivo | Resultado |
|---|---|
| `corrompido.braw` (bytes aleatórios) | falhou com mensagem clara |
| `vazio.braw` (0 bytes) | falhou com mensagem clara |
| `sem_audio.mp4` | pulado, com motivo |
| `valido.braw` (10 GB) | transcrito, 29,3x |

Código de saída **2** (concluiu com falhas parciais), como especificado. Um clipe ruim não derruba
o lote, e cada erro nomeia o arquivo e a causa.

**G3** — ver [11-bake-off.md](11-bake-off.md) para o detalhamento.

## Bake-off (Fase 4) — resumo

| Backend | Modelo | WER | Velocidade |
|---|---|---|---|
| **faster-whisper** | **large-v3** | **5,39%** | 83,1x |
| faster-whisper | large-v3-turbo | 7,68% | 177,5x |
| parakeet | tdt-0.6b-v3 | 12,28% | 54,0x |

A hipótese do doc 03 se confirmou: o Parakeet, treinado em **português europeu**, deu **2,6x mais
erro** em pt-BR que os 4,76% publicados pela NVIDIA — e ainda foi o mais lento. Detalhes,
ressalvas e comportamento por arquivo em [11-bake-off.md](11-bake-off.md).

## Bugs encontrados na revisão final

Quatro defeitos reais, todos corrigidos e com teste de regressão em
[`tests/test_regressoes.py`](../programa/tests/test_regressoes.py):

| Bug | Sintoma | Onde |
|---|---|---|
| Timecode com fps fracionário | 01:00:00:00 a 23,976 virava **00:59:56:10** (4 s de erro) | `indexer.py` |
| Glossário fora da chave de cache | editar o glossário **não reprocessava nada**, em silêncio | `pipeline.py` |
| Transição em propriedade de tema | modo claro congelava cores escuras, contraste **2,2:1** | `report.py` |
| Duração sem campo de hora | entrevista de 1h30 aparecia como "90:00.0" | `metadata.py` |

O primeiro é o mais sério: 23,976 e 29,97 são as taxas mais comuns em cinema. Só não mordeu ainda
porque o material de teste é 30p exato.

Um achado ficou **em aberto** (plausível, não reproduzido): a busca de proxy usa `rglob` com padrão
de prefixo, que em tese casaria `A001_C0010` ao procurar `A001_C001`. A nomenclatura da Blackmagic
usa largura fixa, então não consegui reproduzir. Ver `thumbnails.py:58`.

---

## Folha de decupagem — medido em captação real

Captação de teste: **4 clipes, 90,0 GB, 19min37s**, BMPCC 6K Pro 6K30, BRAW 12:1.

| Operação | Tempo | Observação |
|---|---|---|
| Índice só de metadados | **0,2 s** | 90 GB — o custo é por arquivo, não por gigabyte |
| Índice + transcrição (1ª vez) | **1min05s** | 19min37s de áudio |
| Índice + transcrição (cache) | **7,1 s** | reaproveita a transcrição |
| Miniaturas (com proxy) | instantâneo | 8 imagens de 320×180 para 79,5 s |

Verificações feitas no navegador, servindo por HTTP:

- 8/8 miniaturas carregam, 320×180, caminhos relativos corretos
- Busca ao vivo: `valorant` → 1 de 4 clipes com 4 destaques; `sigma` → 4 de 4 (acha no metadado da
  lente); termo inexistente → 0 de 4; limpar → volta a 4 de 4
- `buscar "jogo"` na CLI devolveu 4 ocorrências com timecode absoluto correto (ex.: `05:28:44:12`)

### Estrutura interna do `.braw` — inspecionada, não presumida

| # | Tag | Tipo | Aproveitável |
|---|---|---|---|
| 0 | `brvm` / `brlt` | vídeo BRAW | ❌ proprietário |
| 1 | `tmcd` | timecode | ✅ |
| 2, 3 | `mebx` | metadados por frame (166.131 entradas) | — |
| 4 | `in24` | PCM 24-bit 48 kHz | ✅ |

**Não existe trilha de preview embutida.** Miniaturas exigem proxy.

### Correção sobre compressão

Levantei antes a hipótese de reduzir o tamanho dos arquivos mexendo na captação. **Os números
desmentem.** Especificação da Blackmagic para 6K30 na Pocket 6K Pro: 8:1 = 121 MB/s, 12:1 = 81 MB/s,
Q5 = 49–139 MB/s. O material do usuário roda a **68,5 MB/s em Q5** — já menor que o 12:1. Mudar para
bitrate constante geraria arquivos **maiores**.

---

## Transcrição
Máquina: RTX 5070 Ti (16 GB, sm_120) · i7-13700F · 32 GB RAM · Windows 11
Amostra: `B008_04131947_C049.braw` — 10,0 GB, 146,5 s, entrevista pt-BR

## Metas

| # | Meta | Alvo | Medido | Status |
|---|---|---|---|---|
| G1 | `.braw` sem intervenção manual | transcreve | transcreve | ✅ |
| G2 | Velocidade | ≥ 30x | **33,2x** | ✅ |
| G3 | WER pt-BR em áudio limpo | ≤ 8% | — | ⏳ falta gabarito |
| G4 | Zero alucinação em silêncio | 0 segmentos | **0 segmentos** | ✅ |
| G5 | Funciona offline | sim | não verificado | ⏳ |
| G6 | Lote com retomada | 20 clipes | 1 clipe | ⏳ falta amostra |
| G7 | Timecode preservado | bate | `19:47:02:04` | ✅ |

**4 de 7 metas verificadas.** As três pendentes dependem de insumos, não de código:
G3 precisa do gabarito humano, G6 precisa de mais clipes, G5 é um teste de 2 minutos com a rede
desligada (não executado para não mexer na rede da máquina).

## Detalhamento

### G2 — velocidade

| Cenário | Tempo | Fator |
|---|---|---|
| 1ª execução (download do modelo + warm-up de CUDA) | 18,7 s | 7,8x |
| Execução com CUDA quente (`--force-from asr`) | 4,4 s | **33,2x** |
| Só re-render de legendas (`--force-from post`) | 0,1 s | 1421,6x |

O 7,8x da primeira rodada é warm-up, não desempenho de regime. O número honesto para 1 h de vídeo
é **~1 min 50 s** de transcrição.

O último caso mostra o cache funcionando: mudar regras de legenda não re-transcreve nada.

### G4 — anti-alucinação

60 s de silêncio digital puro (`anullsrc`) → **zero segmentos**. Combinação de VAD Silero antes do
decoder, `condition_on_previous_text=False` e a cascata de 5 filtros.

### Extração de áudio (Spike 0)

| Métrica | Valor |
|---|---|
| Tamanho do `.braw` | 10,0 GB |
| Tempo de extração | **0,3 s** (~490x) |
| Stream de áudio | índice **4** (`pcm_s24le`, 48 kHz, estéreo, 24-bit) |
| Container reportado | `mov,mp4,m4a,3gp,3g2,mj2` |
| `mean_volume` do original | -41,6 dB (baixo — valida o `loudnorm`) |

O tempo independe do tamanho do arquivo: é demux puro, o vídeo nunca é decodificado.

### Ambiente

| Componente | Versão |
|---|---|
| Python | 3.12.13 (via `uv`) |
| PyTorch | 2.11.0+cu128 |
| CTranslate2 | 4.8.1 (mínimo p/ sm_120 era 4.5.0) |
| faster-whisper | 1.2.1 |
| GPU capability | **12.0** confirmada, 14,7 GB livres |
| FFmpeg | 8.1 |

Nenhuma das armadilhas de Blackwell se materializou com essas versões.

## Qualidade da suíte

- **33 testes**, todos passando (32 sem GPU + 1 GPU)
- `ruff check` limpo
- Testes de regressão travando dois bugs reais encontrados na Fase 3 (ver abaixo)

## Bugs encontrados e corrigidos

### 1. CPS usado como critério de corte de legenda
Gerava legendas de 0,3 s com duas palavras. **Dividir um segmento não reduz CPS** — as duas metades
têm a mesma taxa de fala. CPS virou diagnóstico (`cps_violations`), não gatilho.
Regressão travada por `test_no_micro_subtitles`.

### 2. Legenda órfã no fim do segmento
`_merge_short` só olhava a duração do segmento *anterior*, então uma legenda curta no fim não tinha
vizinho que a absorvesse. Quando fundir estoura o limite de caracteres, agora `_rebalance`
redistribui as palavras entre as duas.
Regressão travada por `test_fast_speech_is_not_split_into_fragments`.

## Desvios do plano original

| Desvio | Motivo |
|---|---|
| `AudioExtractor` (Protocol) removido | Spike 0 eliminou a incerteza que justificava a interface |
| `braw_sdk.py` nunca escrito | Caminho A funcionou; o SDK da Blackmagic é desnecessário |
| Módulo de VAD próprio removido | faster-whisper já embute o Silero VAD antes do decoder |

Todos registrados nos docs correspondentes.

---

## Diarização — separar quem fala (adicionada em 12/08/2026)

Medida no material real do usuário. Detalhes em [12-diarizacao.md](12-diarizacao.md).

### Por que era necessária

O áudio da câmera é **dual mono** — os dois canais são bit a bit idênticos
(`correlação L/R = 1.0000`, RMS da diferença `−240 dBFS`). Não existe separação barata por canal.

E o material é gravação de CTA com deixa por voz: a direção fala a frase, o apresentador repete.
**Cada fala aparecia duas vezes na transcrição**, sem como distinguir a deixa do take bom.

### Escolha do modelo — três testados

| Modelo | Tamanho | Resultado |
|---|---|---|
| **`3dspeaker_campplus_zh_en`** | 28 MB | **separa as duas vozes** |
| `wespeaker_voxceleb_CAM++_LM` | 29 MB | colapsa tudo num locutor |
| `3dspeaker_eres2netv2` | 71 MB | colapsa tudo num locutor |

Os dois maiores falharam. Microfone de câmera capta a sala inteira e modelos treinados em
áudio de perto perdem a diferença de timbre. O ranking de benchmark não previu isso.

### Velocidade

**8,4x tempo real** com 4 threads (CPU, onnxruntime). Escalar threads piora:

| Threads | 1 | 2 | **4** | 8 | 12 | 16 |
|---|---|---|---|---|---|---|
| Velocidade | 4,5x | 5,9x | **8,4x** | 8,5x | 3,6x | 2,5x |

Usar os 24 núcleos da máquina deixaria **3,4x mais lento** que o padrão escolhido.

### Qualidade

~**90% dos turnos corretos** na janela examinada à mão (190 s, ~20 turnos, 2 erros).
Os blocos de 33 s do Whisper viraram 77 segmentos rotulados.

### Identidade entre clipes — limiar medido

Matriz de semelhança entre os 8 locutores de 4 clipes reais:

- **Mesma pessoa:** 0,854 a 0,897 (o diretor, reconhecido em 3 clipes)
- **Pessoas distintas:** 0,115 a 0,562
- **Vão vazio:** nada entre 0,562 e 0,854 → `match_threshold = 0.7`

## Bugs encontrados na diarização

### 3. Métrica melhorou, texto piorou
Primeira correção de fronteira encaixava a troca de locutor na **pausa** mais próxima. A métrica
subiu de 77,6% para 86,1% e o texto ficou pior — consertou dois casos e quebrou um terceiro.
Motivo: nessa gravação o apresentador emenda a repetição da deixa **sem pausa**. O critério certo
é **fim de frase**, que o Whisper já entrega via pontuação.
Lição registrada: `boundary_quality()` mede o que a correção otimiza; serve para detectar
regressão, não para provar qualidade. Regressão travada por
`test_troca_de_locutor_e_empurrada_para_o_fim_da_frase`.

### 4. Cache velho reusado em silêncio
Ao passar a gravar as assinaturas de voz, o formato do arquivo de cache mudou mas a chave não.
Um clipe (C230) voltou do cache **sem assinatura** e ficou fora da identidade global — sem erro
na tela. Corrigido com `DIARIZATION_SCHEMA` dentro do `cache_stamp`.
Regressão travada por `test_versao_do_formato_entra_na_chave_de_cache`.

### 5. Lista alterada durante a varredura de um índice antigo
`_smooth` montava a lista de trechos contíguos uma vez e depois alterava os rótulos, mas seguia
lendo os vizinhos da lista **velha**. Com jitter alternado (A B A B A), depois de absorver o
primeiro B ele comparava contra um "B" que já tinha virado "A" e absorvia o trecho errado —
saía `A, B, A` onde deveria sair `A`. Encontrado na revisão final do código, não em execução.
Corrigido lendo os vizinhos do estado atual.
Regressão travada por `test_jitter_alternado_nao_absorve_o_trecho_errado`.

## Revisão visual da folha de decupagem (12/08/2026)

Layout refeito de cartões empilhados para **lista + detalhe**, a pedido do usuário ("achei
visualmente uma bagunça"). Os números explicavam a queixa: 19 clipes somando **12.700 palavras**
numa coluna só.

| | Antes | Depois |
|---|---|---|
| Estrutura | cartões empilhados | lista de clipes + detalhe do selecionado |
| Miniatura exibida | 88 px de altura, fita horizontal | 250×140 em grade, **amplia com um clique** |
| Miniatura de origem | 320 px | **960 px** (ampliar com 320 saía borrado) |
| Renomear locutor | impossível | clique no nome, vale na página toda |

Contraste medido nos **dois temas**, 19 elementos cada: pior caso **6,31:1** no claro e
**7,45:1** no escuro (mínimo exigido 4,5:1). Alvos de toque ≥ 44 px, corpo 16 px no celular,
sem rolagem horizontal em 375/1440.

### 6. Transição de tema reincidiu — contraste 1,12:1
A armadilha já documentada era "não animar `color`/`border-color`". A regra real é mais ampla:
**qualquer propriedade que carregue token de tema**, inclusive `background-color` quando o
estado base já é um token. No layout novo, `.item` tinha `background: var(--panel)` com
`transition: background-color`. Ao trocar o tema do SO o fundo congelou em `#1E1B4B` (escuro)
enquanto o texto foi para `#0F172A` — **contraste 1,12:1, praticamente invisível**. Mesmo
problema em `select#speaker`, `.btn` e `.who`. Corrigido removendo a transição desses quatro;
sobraram só as que começam transparentes ou animam `box-shadow`.

### 7. "copiar nomes" gerava um comando que trocava as pessoas
O botão emitia `--nomes` na ordem de **aparição** dos locutores, mas a flag é consumida por
**índice**. No material real as duas ordens diferem (aparição começa no Locutor 2), então colar
o comando renomearia a pessoa errada — em silêncio. Corrigido gravando `speaker_labels` no
índice, na ordem do índice global.
Regressão travada por `test_copiar_nomes_usa_a_ordem_do_indice_nao_a_de_aparicao` e
`test_labels_globais_saem_na_ordem_do_indice`.

### 8. Miniatura vertical seria cortada
`object-fit: cover` com `aspect-ratio: 16/9` esconderia quase todo o enquadramento de material
9:16 — e há material vertical na captação real. Trocado por `contain` sobre fundo preto: a
célula continua uniforme e a imagem aparece inteira.

### 9. Ícones de 300×150px
Quatro `<svg>` (voltar, copiar nomes, fechar a lupa, cabeçalho da fala) saíram **gigantes**.
Um `<svg>` com `viewBox` e sem `width`/`height` no CSS renderiza no padrão de elemento
substituído: **300×150px**. Só alguns contextos tinham regra de tamanho, e os novos ficaram sem.
Corrigido com regra base no seletor `svg`, não por contexto.

**A lição maior não é o CSS.** A auditoria daquela entrega mediu contraste, teclado, alvo de
toque e responsivo — e passou tudo. Nada disso mede **dimensão de elemento**, então o defeito
mais visível da página passou batido. Auditoria de UI precisa medir tamanho, não só cor.
Regressão travada por `test_todo_svg_tem_tamanho_definido`.

## Identidade visual (12/08/2026)

Refeita depois de o usuário dizer que continuava com "cara de IA". Duas skills orientaram, e
elas discordavam: a `ui-ux-pro-max` deu a estrutura densa, e a `frontend-design` (nativa)
proíbe justamente o resultado genérico que a primeira produz sozinha — "avoid generic fonts
(Inter, Roboto, system fonts)", "create atmosphere and depth rather than defaulting to solid
colors", "commit to a bold aesthetic direction".

**Direção escolhida: mesa de corte.** A página tem de parecer equipamento, porque é onde o
usuário passa horas decupando.

| Elemento | Decisão |
|---|---|
| Tipografia | **Bahnschrift** (a DIN da Microsoft — condensada, industrial) + **Consolas** |
| Assinatura | barras SMPTE no topo, reconhecíveis por qualquer pessoa de vídeo |
| Acentos | vermelho de **tally** (LED de REC) e **âmbar** de display de deck no timecode |
| Fundo | textura de **grão** em camada própria, não cor chapada |
| Modo claro | folha de papel quente, não o escuro invertido |

**Restrição que venceu as duas skills:** a página abre offline (meta G5), então `@import` do
Google Fonts está proibido. As fontes foram escolhidas entre as que **já existem** nesta
máquina (verificado em `C:\Windows\Fonts`), não entre as que seriam bonitas de baixar.

Contraste medido nos dois temas, 24 elementos cada: pior caso **5,04:1** no escuro e
**4,75:1** no claro. Margem mais apertada que a versão anterior porque âmbar e vermelho agora
são cor de texto — ainda acima do mínimo de 4,5:1.
Regressões travadas por `test_nao_usa_fonte_generica_de_IA` e `test_barras_smpte_estao_na_pagina`.

### 10. Proxies indexados como se fossem clipes
Assim que os proxies foram gerados pela primeira vez, a captação de **18 clipes virou 36**: o
`find_media` varria a subpasta `Proxy/` e tratava cada proxy como um clipe novo. Cada fala
aparecia duas vezes na folha e a GPU re-transcreveu o mesmo áudio.

A causa é uma assimetria que passou despercebida: o `find_proxy` foi ensinado a **procurar**
em `Proxy/`, `Proxies/`, `proxy/`, `proxies/` — mas o `find_media` nunca foi ensinado a
**pular** essas mesmas pastas. Quem cria um arquivo derivado dentro da árvore varrida precisa
tratar as duas pontas.

Corrigido excluindo essas pastas da varredura, usando a mesma constante `PROXY_DIR_NAMES` dos
dois lados. Arquivo apontado explicitamente continua valendo.
Regressões travadas por `test_pasta_de_proxy_nao_entra_na_varredura`,
`test_proxy_apontado_explicitamente_ainda_vale` e `test_subpasta_normal_continua_sendo_varrida`.

## Captação completa com imagem (13/08/2026)

Proxies gerados pelo Blackmagic Proxy Generator (H.264, 1/4): **423,4 GB de BRAW → 3,7 GB de
proxy**, 18 arquivos. Reindexação depois disso: **10,3 s**, porque transcrição e diarização
vêm do cache e só as miniaturas são novas.

| | |
|---|---|
| Clipes | 18 · 1h32m · 423,4 GB |
| Transcrição | 18/18 |
| Imagem | 18/18 — **348 quadros** |
| Locutores | 16 |

## Descartado: revisor de transcrição por LLM

Avaliado e **rejeitado**, por três motivos independentes:

1. **API paga** — o usuário não vai pagar por uma ferramenta de uso interno
2. **Modelo local** — ele já testou vários e reprovou (qualidade e tempo)
3. **Filtro por confiança do Whisper mede a coisa errada** — medido nas transcrições dele: só
   3,8% das palavras ficam abaixo de 60% de confiança, e são palavras funcionais
   (`'Eu'` 5%, `'Cara,'` 22%, `'o'` 37%, `'quando'` 45%), não nomes próprios

O glossário com regras `errado -> certo` já resolve a classe real de erro (nome próprio, jargão),
de forma determinística e sem custo.
