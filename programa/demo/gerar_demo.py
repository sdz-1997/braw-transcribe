"""Gera uma folha de decupagem de DEMONSTRACAO, com dados ficticios.

Serve para ver a pagina sem ter um .braw e para os prints do README. Nada aqui vem de
gravacao real: clipes, falas e metadados sao inventados.

    uv run python demo/gerar_demo.py            # grava em demo/saida/decupagem.html
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from braw_transcribe.indexer import ClipEntry, DecupagemIndex, IndexSegment
from braw_transcribe.metadata import ClipMetadata
from braw_transcribe.report import write_html

SAIDA = Path(__file__).resolve().parent / "saida"
D, E, C = "Direção", "Entrevistada", "Convidado"

# (arquivo, cena, take, bom?, lente, ambiente, dia/noite, timecode, duracao, falas)
CLIPES = [
    ("A001_C003", "1", "2", True, "Sigma 18-35mm", "Interior", "Dia", "10:14:02:00", 94.0, [
        (D, "Pra começar, me conta como foi a primeira vez que você jogou um campeonato."),
        (E, "Foi em 2016, numa lan house do bairro. A gente nem tinha uniforme, "
            "cada um foi com uma camiseta de uma cor."),
        (E, "Perdemos na segunda rodada, mas ali eu soube que queria fazer isso da vida."),
    ]),
    ("A001_C004", "1", "3", False, "Sigma 18-35mm", "Interior", "Dia", "10:16:40:12", 61.5, [
        (D, "Qual foi o momento mais difícil da carreira?"),
        (E, "Quando o time acabou do nada, a duas semanas da final. "
            "Fiquei uns três meses sem abrir o jogo."),
    ]),
    ("A001_C007", "2", "1", True, "Blackmagic 50mm", "Exterior", "Noite", "19:02:11:05", 128.0, [
        (D, "E a torcida? O que muda quando a arena está cheia?"),
        (C, "Muda tudo. Você ouve o grito antes de ver a jogada na tela, "
            "dá um arrepio que não tem treino que prepare."),
        (C, "No campeonato de 2023 eu errei uma granada porque olhei pra arquibancada."),
    ]),
    ("A001_C008", "2", "2", False, "Blackmagic 50mm", "Exterior", "Noite", "19:05:48:20", 45.0, [
        (D, "Repete aquela da granada, mas olhando pra mim."),
        (C, "No campeonato de 2023 eu errei uma granada porque olhei pra arquibancada. "
            "Até hoje o pessoal me zoa."),
    ]),
    ("A002_C001", "3", "1", False, "Laowa 12mm", "Interior", "Dia", "14:30:00:00", 36.0, []),
    ("A002_C002", "4", "1", True, "Sigma 18-35mm", "Interior", "Dia", "15:12:33:08", 82.0, [
        (D, "Que conselho você daria pra quem está começando agora?"),
        (E, "Cuida da cabeça antes da mira. Campeonato se ganha com rotina: "
            "dormir, comer, treinar e descansar."),
    ]),
]


def _thumb(destino: Path, seed: int) -> None:
    """Quadro abstrato no lugar da imagem da camera (precisa do FFmpeg no PATH)."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return
    subprocess.run(
        [ffmpeg, "-y", "-loglevel", "error", "-f", "lavfi",
         "-i", f"gradients=s=960x540:seed={seed}:n=3", "-frames:v", "1", str(destino)],
        check=True,
    )


def gerar() -> Path:
    SAIDA.mkdir(parents=True, exist_ok=True)
    clipes: list[ClipEntry] = []
    for i, (nome, cena, take, bom, lente, amb, dn, tc, dur, falas) in enumerate(CLIPES):
        meta = ClipMetadata(
            path=Path(f"D:/captacao/{nome}.braw"), filename=f"{nome}.braw",
            size_bytes=int(dur * 80_000_000), duration=dur, width=6144, height=3456,
            fps=24.0, timecode=tc, compression="Q0", has_audio=bool(falas),
            audio_channels=2, scene=cena, take=take, good_take=bom, lens=lente,
            environment=amb, day_night=dn, camera_type="Blackmagic PYXIS 6K",
            camera_number="A", date_recorded="2026-11-12",
        )
        segs, t = [], 0.0
        for quem, texto in falas:
            fim = t + max(3.0, len(texto.split()) * 0.42)
            segs.append(IndexSegment(round(t, 1), round(fim, 1), texto, quem))
            t = fim + 1.2
        thumbs = []
        pasta = SAIDA / "miniaturas" / nome
        pasta.mkdir(parents=True, exist_ok=True)
        for q in range(1, 4):
            arq = pasta / f"{q:03d}.jpg"
            _thumb(arq, seed=i * 10 + q)
            if arq.exists():
                thumbs.append(arq.relative_to(SAIDA).as_posix())
        clipes.append(ClipEntry(metadata=meta, segments=segs, thumbnails=thumbs,
                                thumbnail_interval=dur / 4))
    index = DecupagemIndex(root=Path("D:/captacao"), created_at=datetime.now().isoformat(),
                           clips=clipes, speaker_labels=[D, E, C])
    index.save(SAIDA / "indice.json")
    return write_html(index, SAIDA / "decupagem.html", title="Demonstração: bastidores")


if __name__ == "__main__":
    caminho = gerar()
    print(caminho)
    sys.exit(0)
