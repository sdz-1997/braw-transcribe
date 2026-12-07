# 08 — Riscos

Ordenados por impacto × probabilidade. Cada um tem gatilho e plano B **definidos antes de acontecer**.

---

## 🔴 R1 — FFmpeg não lê o áudio do `.braw`

Toda a simplicidade do projeto depende disso. Se cair, entra dependência de SDK C++.

- **Probabilidade:** baixa. A evidência é boa (container MOV com PCM padrão, confirmado pelo autor do `braw-decode`), mas é secundária — não testamos em arquivo real.
- **Impacto:** alto. Muda a estimativa do projeto de forma relevante.
- **Detecção:** Spike 0, primeira tarefa da implementação. ~10 minutos.
- **Plano B:** BRAW SDK via `IBlackmagicRawClipAudio::GetAudioSamples` — API já confirmada, e existe binding Python (`pybraw`) como ponto de partida. A interface `AudioExtractor` isola a troca.
- **Custo do plano B:** +1 a 2 dias, dependência de DLL, cadastro na Blackmagic.

---

## 🔴 R2 — Inferno de dependências do Blackwell (sm_120)

A RTX 5070 Ti é arquitetura nova. As libs estão correndo atrás.

- **Probabilidade:** **alta.** Já há relatos concretos: `int8` quebra com `cuBLAS NOT_SUPPORTED` em RTX 50, e há incompatibilidade conhecida do CTranslate2 com sm_120 (tensor cores INT8 exigem padding que versões antigas não fazem).
- **Impacto:** alto — bloqueia a Fase 2 inteira.
- **Mitigação (aplicar preventivamente):** CTranslate2 ≥ 4.5.0, CUDA 12.8+, PyTorch ≥ 2.7.1 (cu128), e **`compute_type="float16"`, nunca `int8`**.
- **Detecção:** comando `doctor`, implementado já na Fase 0.
- **Plano B:** `whisper.cpp` com CUDA ou Vulkan — não depende da stack Python/CUDA e contorna o problema por completo. Mais lento, porém funcional.
- **Plano C:** CPU. O i7-13700F tem 16 núcleos; `large-v3` roda, mas devagar demais para as metas.

---

## 🟠 R3 — Parakeet decepciona em pt-BR

- **Probabilidade:** média. A própria NVIDIA avisa que o treino usou **português europeu**.
- **Impacto:** baixo — só perdemos a opção mais rápida; o padrão continua sendo o faster-whisper.
- **Detecção:** Fase 4 (bake-off).
- **Plano B:** manter `faster-whisper large-v3` como padrão. Se a velocidade for prioridade, usar `large-v3-turbo`.
- **Nota:** este risco é a razão de existir o bake-off. Já está gerenciado por desenho.

---

## 🟠 R4 — Alucinação vaza para as legendas

- **Probabilidade:** média-alta se as mitigações não forem aplicadas. É o principal modo de falha do Whisper em produção.
- **Impacto:** alto — mina a confiança na ferramenta. Uma frase inventada é pior que uma faltando.
- **Mitigação:** cascata de 5 filtros ([07-qualidade-e-testes](07-qualidade-e-testes.md)).
- **Detecção:** teste G4 (60 s de silêncio → zero segmento) na suíte.
- **Plano B:** marcar segmentos de baixa confiança no JSON e emitir um relatório de trechos suspeitos, em vez de descartar em silêncio.

---

## 🟠 R5 — Sem gabarito humano, a Fase 4 não acontece

- **Probabilidade:** média. Transcrever 10 minutos à mão dá trabalho e é fácil adiar.
- **Impacto:** médio — sem isso, escolha de modelo e calibragem de limiares viram chute.
- **Mitigação:** pedir cedo, junto com os `.braw` de amostra. 10 minutos é o mínimo viável.
- **Plano B:** usar um subconjunto do Common Voice pt-BR. Serve para comparação relativa, mas **não representa** áudio de campo com ruído — registre a limitação no relatório.

---

## 🟡 R6 — VRAM insuficiente durante o bake-off

- **Probabilidade:** média. 16 GB bastam para um `large-v3` com folga, mas o bake-off carrega 4 modelos em sequência.
- **Impacto:** baixo, se `unload()` estiver implementado.
- **Mitigação:** `ASRBackend.unload()` obrigatório na interface; `torch.cuda.empty_cache()` entre modelos; rodar um por processo se necessário.

---

## 🟡 R7 — Áudio de campo pior que o esperado

Vento, fala sobreposta, música de fundo, mic distante. WER dispara e nenhum modelo salva.

- **Probabilidade:** média — depende do material real do usuário.
- **Impacto:** médio. Afeta a meta G3, não a viabilidade.
- **Mitigação:** flag `--denoise`; usar `--audio-from` quando houver gravação de duplo-sistema (áudio de gravador externo costuma ser muito melhor que o da câmera).
- **Expectativa honesta:** a meta de WER ≤ 8% vale para **áudio limpo**. Em áudio de campo ruim, 15–25% é realista, e a ferramenta continua útil como rascunho.

---

## 🟡 R8 — Python 3.14 no PATH atrapalha

- **Probabilidade:** média. O `python` global é 3.14.4; é fácil um comando escapar para ele.
- **Impacto:** baixo, mas gera erro confuso de wheel ausente.
- **Mitigação:** sempre `uv run`; `.python-version` fixado no repositório; `doctor` valida a versão em uso.

---

## 🟢 R9 — Diarização (pyannote) exige token e aceite de termos

- **Probabilidade:** alta, mas só afeta a Fase 6 (opcional).
- **Mitigação:** manter atrás de `--diarize`, com mensagem clara sobre como obter o token do Hugging Face. Nunca no caminho padrão.

---

## 🟢 R10 — Escopo inflando

Watch folder, GUI, resumo por LLM, corte automático — tudo tentador e tudo fora do escopo.

- **Mitigação:** o não-escopo de [01-visao-geral](01-visao-geral.md) é explícito. Ideias novas viram itens da Fase 6, não desvios das fases 0–5.

---

## Resumo dos gatilhos

| Se... | Então... |
|---|---|
| Spike 0 falhar | Caminho B (BRAW SDK) — avisar o usuário sobre o prazo |
| `doctor` acusar sm_120 quebrado | Fixar `float16`; persistindo, migrar para `whisper.cpp` |
| Bake-off der Parakeet pior | Manter faster-whisper — decisão já é o padrão |
| Usuário não fornecer gabarito | Rodar a Fase 4 com Common Voice e registrar a ressalva |
| VRAM estourar no bake-off | Um modelo por processo |
