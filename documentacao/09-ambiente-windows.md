# 09 — Ambiente Windows (esta máquina)

Levantamento feito em 02/08/2026 na máquina alvo. Os números abaixo não são suposições.

## Hardware

| Componente | Valor | Implicação |
|---|---|---|
| GPU | **NVIDIA GeForce RTX 5070 Ti, 16.303 MiB** | ⚠️ Blackwell, **sm_120** — ver armadilha 2 |
| Driver | 596.49 | Recente, ok |
| CPU | Intel i7-13700F, 16 núcleos / 24 threads | Bom fallback de CPU |
| RAM | 31,8 GB | Suficiente |
| Disco S: | 630,6 GB livres | Sobra para modelos e cache |
| Disco C: | 275 GB livres | Cache do HF vai para cá por padrão |

16 GB de VRAM comportam `large-v3` em `float16` com folga. O gargalo do bake-off não é capacidade, é
**não liberar memória entre modelos**.

## Software instalado

| Ferramenta | Estado |
|---|---|
| Python | `C:\Python314\python.exe` — **3.14.4** ⚠️ novo demais |
| `uv` | `C:\Users\%USERNAME%\.local\bin\uv.exe` ✅ é o caminho a usar |
| FFmpeg | **8.1**, em `C:\Users\%USERNAME%\Downloads\ffmpeg-8.1-essentials_build\...` ⚠️ caminho frágil |
| Git | `C:\Program Files\Git\cmd\git.exe` ✅ |
| Node | `C:\Program Files\nodejs\node.exe` ✅ |
| conda | ausente — irrelevante, usamos `uv` |
| Blackmagic | **nada instalado** — sem Resolve, sem SDK |

Que a Blackmagic não esteja instalada **reforça a escolha do Caminho A**: a solução por FFmpeg não
adiciona nada de novo à máquina.

---

## Armadilha 1 — Python 3.14 é novo demais

PyTorch, CTranslate2 e NeMo não publicam wheels para 3.14. Instalar direto resulta em tentativa de
compilar da fonte, que falha.

```bash
uv python install 3.12
uv venv --python 3.12
```

Fixe `.python-version` com `3.12` na raiz do repositório e **sempre** use `uv run`. Um `pip install`
solto vai para o 3.14 e produz erro confuso.

---

## Armadilha 2 — Blackwell / sm_120 ⚠️ a mais importante

A RTX 50 tem compute capability **12.0**. CUDA 11.8 só vai até sm_90, então qualquer stack antiga
simplesmente não funciona.

**Versões mínimas:**

| Pacote | Mínimo | Motivo |
|---|---|---|
| CUDA | **12.8** | Blackwell exige 12.8+ |
| CTranslate2 | **4.5.0** | Primeira versão confirmada com sm_120 |
| PyTorch | **2.7.1** (build cu128) | Suporte a sm_120 |
| cuDNN | **9.x** | CTranslate2 atual exige cuDNN 9 |

**O bug do `int8`:** há incompatibilidade conhecida do CTranslate2 com sm_120 — os tensor cores INT8
dessas placas exigem um padding que versões antigas da biblioteca não faziam. O sintoma é crash com
`cuBLAS NOT_SUPPORTED`, e o contorno é usar `float16`.

```toml
[asr]
compute_type = "float16"   # ⚠️ NUNCA "int8" nesta GPU
```

Com 16 GB de VRAM, `float16` não é sacrifício — `int8` existiria só para economizar memória que aqui
sobra.

Instalação do PyTorch:
```bash
uv pip install torch --index-url https://download.pytorch.org/whl/cu128
```

Validação:
```python
import torch

assert torch.cuda.is_available()
assert torch.cuda.get_device_capability() == (12, 0)  # Blackwell
```

---

## Armadilha 3 — FFmpeg em `~/Downloads`

Um caminho dentro de `Downloads` é convite a quebrar (limpeza de disco, atualização, mover pasta).

1. Mover para `C:\tools\ffmpeg\bin\`
2. Adicionar ao PATH do sistema
3. Confirmar em um shell **novo**: `ffmpeg -version` e `ffprobe -version`

`ffprobe` é tão essencial quanto o `ffmpeg` aqui — o módulo `probe` depende dele.

Alternativa: fixar o caminho em `config.toml` (`[tools] ffmpeg_path = ...`) e deixar o `doctor`
validar. Menos frágil que depender do PATH, e vale implementar de qualquer forma.

---

## Armadilha 4 — cache de modelos vai para o C:

Por padrão o Hugging Face grava em `C:\Users\%USERNAME%\.cache\huggingface`. `large-v3` tem ~3 GB, e o
bake-off baixa 4 modelos.

O disco S: tem 630 GB livres. Redirecionar:

```powershell
[Environment]::SetEnvironmentVariable("HF_HOME", "S:\models\huggingface", "User")
```

---

## Armadilha 5 — PowerShell 5.1

O shell desta máquina é **Windows PowerShell 5.1**, não PowerShell 7.

- `&&` e `||` **não existem** → use `;` ou `if ($?) { ... }`
- Sem operadores ternário, `??` e `?.`
- `Set-Content`/`Add-Content` usam o codepage ANSI do sistema → passe `-Encoding utf8` sempre que
  outro programa for ler o arquivo

Isso importa muito para os arquivos de saída: **SRT e VTT precisam ser UTF-8**, ou acentos do
português viram lixo. Escreva sempre com encoding explícito, tanto no Python (`encoding="utf-8"`)
quanto em qualquer script auxiliar.

---

## Ordem de setup

```bash
# 1. Python
uv python install 3.12
uv venv --python 3.12

# 2. PyTorch com CUDA 12.8 (Blackwell)
uv pip install torch --index-url https://download.pytorch.org/whl/cu128

# 3. ASR
uv pip install "faster-whisper>=1.1.0" "ctranslate2>=4.5.0"

# 4. Restante
uv pip install typer pydantic pydantic-settings rich jiwer

# 5. Validar
uv run braw-transcribe doctor
```

## O que o `doctor` deve verificar

- [ ] Python é 3.12.x (não 3.14)
- [ ] `ffmpeg` e `ffprobe` executáveis e versão
- [ ] `torch.cuda.is_available()`
- [ ] Compute capability = (12, 0) → alerta se `compute_type=int8` estiver configurado
- [ ] CTranslate2 ≥ 4.5.0
- [ ] PyTorch ≥ 2.7.1 com build cu128
- [ ] VRAM total e livre
- [ ] `HF_HOME` e espaço livre no disco de cache
- [ ] Modelos já baixados

## Fontes

- [CTranslate2 4.5.0+ confirmado com sm_120 (whisperX #1211)](https://github.com/m-bain/whisperX/issues/1211)
- [Crash de int8 em RTX 50 / cuBLAS NOT_SUPPORTED (SubtitleEdit #10180)](https://github.com/SubtitleEdit/subtitleedit/issues/10180)
- [Suporte a sm_120 em builds estáveis do PyTorch (#164342)](https://github.com/pytorch/pytorch/issues/164342)
- [CUDA 12.8 / PyTorch 2.7+ para Blackwell (whishper #172)](https://github.com/pluja/whishper/issues/172)
- [faster-whisper — requisitos de CUDA/cuDNN](https://github.com/SYSTRAN/faster-whisper)
