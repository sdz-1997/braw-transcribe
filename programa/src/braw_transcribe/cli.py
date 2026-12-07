"""Interface de linha de comando. Contrato definido em docs/05-cli-e-config.md."""

from __future__ import annotations

import contextlib
import sys
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from . import __version__
from . import doctor as doctor_mod
from .config import load_config
from .probe import ProbeError
from .probe import probe as probe_file


def _saida_utf8() -> None:
    """Forca UTF-8 na saida do terminal, tolerando o que a fonte nao souber desenhar.

    No Windows a saida assume o codepage ANSI (cp1252) quando nao e um console interativo —
    e ai qualquer caractere fora dele derruba o comando com UnicodeEncodeError. Nao e teoria:
    o `verificar` quebrava no "v Tudo nos conformes", ou seja, EXATAMENTE no caminho em que
    esta tudo certo. Acento em portugues cai na mesma armadilha.

    errors="replace" e deliberado: perder um simbolo no desenho e aceitavel, abortar um lote
    de transcricao no meio por causa de um caractere nao e.
    """
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            # stream substituido ou fechado (pytest, pipe morto): segue com o que houver
            with contextlib.suppress(OSError, ValueError):
                stream.reconfigure(encoding="utf-8", errors="replace")


_saida_utf8()

app = typer.Typer(
    name="braw-transcribe",
    help="Pipeline local de transcricao pt-BR com suporte a Blackmagic RAW (.braw).",
    no_args_is_help=True,
    add_completion=False,
)
console = Console()

_STATUS_STYLE = {"ok": "green", "warn": "yellow", "fail": "red"}
_STATUS_ICON = {"ok": "OK", "warn": "!!", "fail": "XX"}


def _version_callback(value: bool) -> None:
    if value:
        console.print(f"braw-transcribe {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool, typer.Option("--version", callback=_version_callback, is_eager=True)
    ] = False,
) -> None:
    pass


@app.command()
def doctor(
    config: Annotated[Path | None, typer.Option("--config", help="Arquivo de configuracao")] = None,
) -> None:
    """Valida o ambiente: Python, FFmpeg, CUDA, VRAM e versoes criticas."""
    cfg = load_config(config)
    checks = doctor_mod.run_all(cfg)

    table = Table(show_header=True, header_style="bold")
    table.add_column("", width=2)
    table.add_column("Verificacao", style="bold")
    table.add_column("Valor")
    for c in checks:
        table.add_row(
            f"[{_STATUS_STYLE[c.status]}]{_STATUS_ICON[c.status]}[/]",
            c.name,
            c.detail,
        )
    console.print(table)

    hints = [c for c in checks if c.hint]
    if hints:
        console.print("\n[bold]Pendencias:[/bold]")
        for c in hints:
            console.print(f"  [{_STATUS_STYLE[c.status]}]•[/] [bold]{c.name}[/]: {c.hint}")

    failures = [c for c in checks if c.status == "fail"]
    warnings = [c for c in checks if c.status == "warn"]
    if failures:
        console.print(f"\n[red]{len(failures)} verificacao(oes) critica(s) falhou(aram).[/red]")
        raise typer.Exit(1)
    if warnings:
        console.print(
            f"\n[yellow]Sem falhas criticas, mas ha {len(warnings)} pendencia(s) acima.[/yellow]"
        )
    else:
        console.print("\n[green]Ambiente pronto.[/green]")


@app.command()
def verificar(
    rapido: Annotated[
        bool, typer.Option("--rapido", help="Pula a suite de testes, so checa o ambiente")
    ] = False,
    config: Annotated[Path | None, typer.Option("--config")] = None,
) -> None:
    """Checa se esta tudo funcionando: ambiente, dependencias e suite de testes.

    Rode isto depois de mexer no codigo, atualizar dependencias ou trocar de maquina — nao
    em intervalo de tempo. Projeto parado nao se degrada sozinho.
    """
    import subprocess
    import sys

    cfg = load_config(config)
    problemas: list[str] = []

    console.print("\n[bold]1. Ambiente[/bold]")
    checks = doctor_mod.run_all(cfg)
    for c in checks:
        console.print(
            f"  [{_STATUS_STYLE[c.status]}]{_STATUS_ICON[c.status]}[/] {c.name}: {c.detail}"
        )
    falhas = [c for c in checks if c.status == "fail"]
    avisos = [c for c in checks if c.status == "warn"]
    if falhas:
        problemas.append(f"{len(falhas)} verificacao(oes) de ambiente falhou(aram)")
    for c in avisos:
        if c.hint:
            console.print(f"     [yellow]->[/yellow] [dim]{c.hint}[/dim]")

    if rapido:
        console.print("\n[dim]Suite de testes pulada (--rapido).[/dim]")
    else:
        console.print("\n[bold]2. Suite de testes[/bold]")
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "--no-header"],
            cwd=Path(__file__).resolve().parents[2],
            capture_output=True,
            text=True,
            check=False,
        )
        resumo = [ln for ln in (proc.stdout or "").splitlines() if ln.strip()]
        console.print(f"  {resumo[-1] if resumo else 'sem saida'}")
        if proc.returncode != 0:
            problemas.append("testes falharam")
            for ln in resumo[-15:]:
                console.print(f"  [dim]{ln}[/dim]")

    console.print()
    if problemas:
        for p in problemas:
            console.print(f"[red]✗[/red] {p}")
        raise typer.Exit(1)
    # Aviso nao e falha, mas dizer "tudo nos conformes" com pendencia na tela e mentira.
    if avisos:
        console.print(
            f"[green]✓ Nada quebrado[/green], mas ha [yellow]{len(avisos)} pendencia(s)[/yellow] "
            "acima que valem atencao.\n"
        )
    else:
        console.print("[green]✓ Tudo nos conformes.[/green]\n")


@app.command()
def probe(
    entrada: Annotated[Path, typer.Argument(help="Arquivo de midia a inspecionar")],
    config: Annotated[Path | None, typer.Option("--config")] = None,
) -> None:
    """Inspeciona um arquivo: tem trilha de audio? quantos canais? qual o timecode?"""
    cfg = load_config(config)
    try:
        result = probe_file(entrada, cfg)
    except ProbeError as exc:
        console.print(f"[red]Erro:[/red] {exc}")
        raise typer.Exit(1) from exc

    table = Table(show_header=False, box=None)
    table.add_column(style="bold")
    table.add_column()
    table.add_row("Arquivo", result.source_path.name)
    table.add_row("Container", result.container)
    mins, secs = divmod(result.duration, 60)
    table.add_row("Duracao", f"{int(mins)}:{secs:05.2f} ({result.duration:.3f} s)")
    table.add_row("Video", "sim" if result.has_video else "nao")
    table.add_row("Timecode", result.timecode or "—")
    console.print(table)

    if not result.has_audio:
        console.print(
            "\n[red]Este clipe nao possui trilha de audio — nao ha o que transcrever.[/red]"
        )
        raise typer.Exit(1)

    console.print(f"\n[bold]Trilhas de audio ({len(result.audio_streams)}):[/bold]")
    at = Table(show_header=True, header_style="bold")
    at.add_column("Stream")
    at.add_column("Codec")
    at.add_column("Taxa")
    at.add_column("Canais")
    at.add_column("Bits")
    for s in result.audio_streams:
        at.add_row(
            str(s.index),
            s.codec_name,
            f"{s.sample_rate} Hz",
            str(s.channels),
            str(s.bits_per_raw_sample or "—"),
        )
    console.print(at)


def _not_yet(fase: str) -> None:
    console.print(f"[yellow]Ainda nao implementado.[/yellow] Previsto para a {fase}.")
    console.print("Ver [bold]docs/06-plano-execucao.md[/bold].")
    raise typer.Exit(1)


def _aplicar_diarizacao(cfg, diarizar: bool | None, locutores: int | None, nomes: str | None):
    """Traduz as flags de locutor para a configuracao.

    Passar --locutores LIGA a diarizacao sozinho: quem informa quantas pessoas falam esta
    obviamente pedindo para separa-las, e exigir as duas flags juntas so geraria a duvida
    "por que nao funcionou?".
    """
    if locutores is not None:
        cfg.diarize.num_speakers = locutores
        cfg.diarize.enabled = True
    if nomes:
        cfg.diarize.labels = [n.strip() for n in nomes.split(",") if n.strip()]
        cfg.diarize.enabled = True
    if diarizar is not None:
        cfg.diarize.enabled = diarizar
    return cfg


DIARIZAR_HELP = "Separar quem fala (precisa dos modelos: models --baixar-diarizacao)"
LOCUTORES_HELP = "Quantas pessoas falam. -1 descobre sozinho, mas informar melhora MUITO"
NOMES_HELP = 'Nomes na ordem de aparicao, ex: "Direcao,Apresentador"'


@app.command()
def run(
    entrada: Annotated[Path, typer.Argument(help="Arquivo ou pasta")],
    diarizar: Annotated[
        bool | None, typer.Option("--diarizar/--sem-diarizar", help=DIARIZAR_HELP)
    ] = None,
    locutores: Annotated[int | None, typer.Option("--locutores", help=LOCUTORES_HELP)] = None,
    nomes: Annotated[str | None, typer.Option("--nomes", help=NOMES_HELP)] = None,
    output: Annotated[Path | None, typer.Option("-o", "--output")] = None,
    # None (e nao um padrao literal) para que o config.toml consiga valer quando -f e omitido
    formats: Annotated[str | None, typer.Option("-f", "--format")] = None,
    recursive: Annotated[bool, typer.Option("-r", "--recursive")] = False,
    audio_from: Annotated[
        Path | None, typer.Option("--audio-from", help="Audio externo (duplo-sistema)")
    ] = None,
    glossary: Annotated[Path | None, typer.Option("--glossary")] = None,
    model: Annotated[str | None, typer.Option("--model")] = None,
    backend: Annotated[str | None, typer.Option("--backend")] = None,
    device: Annotated[str | None, typer.Option("--device")] = None,
    compute_type: Annotated[str | None, typer.Option("--compute-type")] = None,
    force_from: Annotated[
        str | None, typer.Option("--force-from", help="extract|preprocess|asr|post")
    ] = None,
    dry_run: Annotated[bool, typer.Option("--dry-run")] = False,
    config: Annotated[Path | None, typer.Option("--config")] = None,
) -> None:
    """Transcreve um arquivo ou uma pasta inteira."""
    from .asr import get_backend
    from .diarize import GlobalSpeakers
    from .pipeline import find_media, process_one

    cfg = load_config(config)
    # Flags de CLI sobrescrevem o arquivo de configuracao (docs/05)
    if model:
        cfg.asr.model = model
    if backend:
        cfg.asr.backend = backend
    if device:
        cfg.asr.device = device
    if compute_type:
        cfg.asr.compute_type = compute_type
    if glossary:
        cfg.postprocess.glossary_file = str(glossary)
    if recursive:
        cfg.input.recursive = True
    _aplicar_diarizacao(cfg, diarizar, locutores, nomes)

    fmt_list = (
        [f.strip() for f in formats.split(",") if f.strip()] if formats else cfg.output.formats
    )

    if not entrada.exists():
        console.print(f"[red]Erro:[/red] nao encontrado: {entrada}")
        raise typer.Exit(1)

    files = find_media(entrada, cfg.input.recursive)
    if not files:
        console.print(f"[yellow]Nenhum arquivo de midia encontrado em {entrada}[/yellow]")
        raise typer.Exit(1)

    if dry_run:
        console.print(f"[bold]{len(files)} arquivo(s) seriam processados:[/bold]")
        for f in files:
            console.print(f"  {f}")
        return

    console.print(
        f"\n  Encontrados [bold]{len(files)}[/bold] arquivo(s)\n"
        f"  Backend: [bold]{cfg.asr.backend} {cfg.asr.model}[/bold] "
        f"({cfg.asr.device}, {cfg.asr.compute_type})\n"
    )

    # Carrega o modelo UMA vez para o lote inteiro
    shared = get_backend(cfg.asr.backend)
    shared.load(cfg)

    results = []
    # Num lote, o mesmo locutor precisa receber o mesmo numero em todos os arquivos.
    vozes = GlobalSpeakers(cfg) if cfg.diarize.enabled and len(files) > 1 else None
    try:
        for i, f in enumerate(files, start=1):
            console.print(f"  [{i}/{len(files)}] {f.name} ... ", end="")
            r = process_one(
                f,
                cfg,
                speakers=vozes,
                out_dir=output,
                formats=fmt_list,
                audio_from=audio_from,
                force_from=force_from,
                backend_instance=shared,
            )
            results.append(r)
            if r.skipped_reason:
                console.print(f"[yellow]pulado ({r.skipped_reason})[/yellow]")
            elif r.ok:
                console.print(
                    f"[green]ok[/green] {r.elapsed:.1f}s ([bold]{r.speed_factor:.1f}x[/bold])"
                )
            else:
                console.print(f"[red]falhou[/red] — {r.error}")
    finally:
        shared.unload()

    ok = [r for r in results if r.ok and not r.skipped_reason]
    skipped = [r for r in results if r.skipped_reason]
    failed = [r for r in results if not r.ok]

    total_audio = sum(r.duration_audio for r in ok)
    total_time = sum(r.elapsed for r in ok)
    console.print(
        f"\n  Concluido: [green]{len(ok)} ok[/green] · "
        f"[yellow]{len(skipped)} pulado(s)[/yellow] · [red]{len(failed)} falha(s)[/red]"
    )
    if total_time > 0:
        console.print(f"  Media: [bold]{total_audio / total_time:.1f}x[/bold] tempo real")

    dropped_total = sum(len(r.dropped or []) for r in ok)
    if dropped_total:
        console.print(
            f"  [dim]{dropped_total} segmento(s) descartado(s) pelo anti-alucinacao[/dim]"
        )

    if failed:
        raise typer.Exit(2)


@app.command()
def indexar(
    entrada: Annotated[Path, typer.Argument(help="Pasta da captacao (ou um arquivo)")],
    diarizar: Annotated[
        bool | None, typer.Option("--diarizar/--sem-diarizar", help=DIARIZAR_HELP)
    ] = None,
    locutores: Annotated[int | None, typer.Option("--locutores", help=LOCUTORES_HELP)] = None,
    nomes: Annotated[str | None, typer.Option("--nomes", help=NOMES_HELP)] = None,
    output: Annotated[Path | None, typer.Option("-o", "--output", help="Pasta do indice")] = None,
    recursive: Annotated[bool | None, typer.Option("-r/-R", "--recursive/--sem-subpastas")] = None,
    transcricao: Annotated[
        bool, typer.Option("--transcricao/--sem-transcricao", help="Transcrever o audio")
    ] = True,
    miniaturas: Annotated[
        bool, typer.Option("--miniaturas/--sem-miniaturas", help="Gerar miniaturas dos proxies")
    ] = True,
    intervalo: Annotated[
        float | None, typer.Option("--intervalo", help="Segundos entre miniaturas")
    ] = None,
    proxy_dir: Annotated[
        list[Path] | None, typer.Option("--proxy-dir", help="Pasta extra de proxies")
    ] = None,
    excluir: Annotated[
        str | None,
        typer.Option("--excluir", help='Clipes fora da decupagem, ex: "C236,C237" (bastidor)'),
    ] = None,
    titulo: Annotated[str | None, typer.Option("--titulo")] = None,
    abrir: Annotated[bool, typer.Option("--abrir", help="Abrir no navegador ao terminar")] = False,
    force_from: Annotated[str | None, typer.Option("--force-from")] = None,
    config: Annotated[Path | None, typer.Option("--config")] = None,
) -> None:
    """Monta a folha de decupagem: metadados + transcricao + miniaturas em uma pagina HTML."""
    import time
    import webbrowser

    from .indexer import INDEX_FILENAME, build_index, elapsed_str
    from .report import write_html

    cfg = load_config(config)
    _aplicar_diarizacao(cfg, diarizar, locutores, nomes)
    d = cfg.decupagem
    if recursive is not None:
        d.recursive = recursive
    if intervalo is not None:
        d.thumbnail_interval = intervalo
    d.transcribe = transcricao and d.transcribe
    d.thumbnails = miniaturas and d.thumbnails
    if excluir:
        d.excluir = [x.strip() for x in excluir.split(",") if x.strip()]

    if not entrada.exists():
        console.print(f"[red]Erro:[/red] nao encontrado: {entrada}")
        raise typer.Exit(1)

    out_dir = output or cfg.resolved_decupagem_dir()
    proxy_dirs = [Path(p) for p in d.proxy_dirs] + list(proxy_dir or [])

    etapas = ["metadados"]
    if d.transcribe:
        etapas.append("transcricao")
    if d.thumbnails:
        etapas.append("miniaturas")
    console.print(f"\n  Indexando [bold]{entrada}[/bold]")
    console.print(f"  Etapas: {' + '.join(etapas)}\n")

    started = time.perf_counter()
    last_shown = {"n": 0}

    def on_progress(p) -> None:
        if p.stage == "erro":
            console.print(f"  [{p.current}/{p.total}] {p.clip.name} [red]erro:[/red] {p.note}")
        elif p.stage == "metadados" and p.current != last_shown["n"]:
            last_shown["n"] = p.current
            console.print(f"  [{p.current}/{p.total}] {p.clip.name} ... ", end="")
        elif p.stage == "pronto":
            console.print("[green]ok[/green]")

    index = build_index(
        entrada,
        cfg,
        recursive=d.recursive,
        transcribe=d.transcribe,
        thumbnails=d.thumbnails,
        thumbnail_interval=d.thumbnail_interval,
        thumbnail_width=d.thumbnail_width,
        max_thumbnails=d.max_thumbnails,
        proxy_dirs=proxy_dirs,
        out_dir=out_dir,
        force_from=force_from,
        excluir=d.excluir,
        on_progress=on_progress,
    )

    if not index.clips:
        console.print("\n[yellow]Nenhum clipe indexado.[/yellow]")
        raise typer.Exit(1)

    index.save(out_dir / INDEX_FILENAME)
    html = write_html(index, out_dir / "decupagem.html", titulo)

    s = index.summary
    com_texto = sum(1 for c in index.clips if c.has_transcript)
    com_imagem = sum(1 for c in index.clips if c.thumbnails)
    sem_imagem = s.total_clips - com_imagem

    console.print(
        f"\n  [bold]{s.total_clips}[/bold] clipes · [bold]{s.duration_str}[/bold] · "
        f"[bold]{s.total_gb:.1f} GB[/bold]"
    )
    if index.good_take_in_use:
        console.print(
            f"  Takes: [green]{s.good_takes} bons[/green] · [red]{s.bad_takes} descartados[/red] · "
            f"{s.unmarked_takes} sem marcacao"
        )
    else:
        console.print(
            "  [dim]Nenhum take marcado como bom na camera — filtro de takes desativado.[/dim]"
        )
    console.print(
        f"  Transcricao: {com_texto}/{s.total_clips} · Imagem: {com_imagem}/{s.total_clips}"
    )
    if sem_imagem and d.thumbnails:
        console.print(
            f"  [yellow]{sem_imagem} clipe(s) sem miniatura[/yellow] — gere proxies com o "
            "Blackmagic Proxy Generator e rode de novo"
        )
    console.print(f"\n  Folha de decupagem: [bold]{html}[/bold]")
    console.print(f"  Tempo: {elapsed_str(started)}\n")

    if abrir:
        webbrowser.open(html.resolve().as_uri())


@app.command()
def exportar(
    entrada: Annotated[
        Path | None, typer.Argument(help="Pasta da captacao (usa o indice ja gerado)")
    ] = None,
    output: Annotated[Path | None, typer.Option("-o", "--output", help="Arquivo .xlsx")] = None,
    indice: Annotated[Path | None, typer.Option("--indice", help="Caminho do indice.json")] = None,
    direcao: Annotated[
        str | None,
        typer.Option("--direcao", help="Nome da voz que faz as perguntas (vira TIPO=P)"),
    ] = None,
    uma_aba: Annotated[
        bool, typer.Option("--uma-aba", help="Tudo numa aba so, em vez de uma por entrevistado")
    ] = False,
    config: Annotated[Path | None, typer.Option("--config")] = None,
) -> None:
    """Exporta a decupagem para planilha (.xlsx), uma aba por entrevistado."""
    from .excel import ExcelError, detect_director, group_by_interviewee, write_xlsx
    from .indexer import INDEX_FILENAME, DecupagemIndex

    cfg = load_config(config)
    caminho = indice or (cfg.resolved_decupagem_dir() / INDEX_FILENAME)
    try:
        idx = DecupagemIndex.load(caminho)
    except FileNotFoundError as exc:
        console.print(f"[red]Erro:[/red] {exc}")
        raise typer.Exit(1) from exc

    if entrada and str(idx.root) != str(entrada):
        console.print(f"[yellow]Aviso:[/yellow] o indice em {caminho} e de {idx.root}")

    quem = direcao or detect_director(idx)
    destino = output or (caminho.parent / "decupagem.xlsx")
    try:
        escrito = write_xlsx(idx, destino, director=quem, uma_aba=uma_aba)
    except ExcelError as exc:
        console.print(f"[red]Erro:[/red] {exc}")
        raise typer.Exit(1) from exc

    grupos = {"DECUPAGEM": idx.clips} if uma_aba else group_by_interviewee(idx, quem)
    console.print(f"\n  Perguntas (P): [bold]{quem or 'nenhuma voz recorrente'}[/bold]")
    table = Table(show_header=True, header_style="bold")
    table.add_column("Aba")
    table.add_column("Clipes", justify="right")
    for nome, clipes in grupos.items():
        table.add_row(nome, str(len(clipes)))
    console.print(table)
    console.print(f"\n  Planilha: [bold]{escrito}[/bold]")
    if not direcao and quem:
        console.print(
            "  [dim]A voz das perguntas foi deduzida (aparece em mais clipes e fala menos).\n"
            '  Se errou, refaca com --direcao "Nome da voz".[/dim]'
        )


@app.command()
def planilha(
    json_path: Annotated[Path, typer.Argument(help="JSON exportado da ElevenLabs")],
    nome: Annotated[str, typer.Option("--nome", help='Entrevistado, ex: "NYVI ESTEPHAN"')],
    arquivo: Annotated[
        str | None, typer.Option("--arquivo", help="Nome do clipe bruto na coluna ARQUIVO")
    ] = None,
    entrevistado_id: Annotated[
        str | None,
        typer.Option("--voz", help="Locutor do entrevistado (padrao: o que fala mais)"),
    ] = None,
    manter_deixas: Annotated[
        bool,
        typer.Option("--manter-deixas", help="Nao remover a deixa ditada nas gravacoes de CTA"),
    ] = False,
    saida: Annotated[Path | None, typer.Option("-o", "--output")] = None,
    correcoes: Annotated[
        Path | None, typer.Option("--correcoes", help="Arquivo de correcoes errado -> certo")
    ] = None,
    config: Annotated[Path | None, typer.Option("--config")] = None,
) -> None:
    """Importa um JSON da ElevenLabs e acrescenta a aba do entrevistado na planilha."""
    from .importar import carregar, escrever, linhas_para_planilha
    from .postprocess.glossary import load_glossary

    if not json_path.is_file():
        console.print(f"[red]Erro:[/red] nao encontrado: {json_path}")
        raise typer.Exit(1)

    cfg = load_config(config)
    padrao_corr = Path(__file__).resolve().parents[3] / "correcoes.txt"
    caminho_corr = correcoes or (padrao_corr if padrao_corr.is_file() else None)
    glossario = load_glossary(caminho_corr) if caminho_corr else None

    tr = carregar(json_path, glossario)
    voz = entrevistado_id or tr.principal
    if voz not in tr.contagem:
        console.print(f"[red]Erro:[/red] voz {voz!r} nao existe. Disponiveis: {list(tr.contagem)}")
        raise typer.Exit(1)

    rotulo_arquivo = arquivo or json_path.stem.replace("_por", "")
    linhas = linhas_para_planilha(tr, voz, rotulo_arquivo, manter_deixas=manter_deixas)
    destino = saida or (
        Path(cfg.output.directory or ".").expanduser() / "Decupagem.xlsx"
    )
    escrito, nova = escrever(destino, nome, rotulo_arquivo, linhas)

    tabela = Table(show_header=True, header_style="bold")
    tabela.add_column("Voz")
    tabela.add_column("Palavras", justify="right")
    tabela.add_column("Vira")
    for k, n in sorted(tr.contagem.items(), key=lambda kv: -kv[1]):
        tabela.add_row(k, str(n), "R (entrevistado)" if k == voz else "P")
    console.print(tabela)

    p = sum(1 for _, t, _ in linhas if t == "P")
    r = len(linhas) - p
    estado = "nova" if nova else "acrescentada"
    console.print("")
    console.print(f"  {rotulo_arquivo} -> aba [bold]{nome}[/bold] ({estado})")
    console.print(f"  {len(linhas)} falas: {r} do entrevistado, {p} da producao")
    if tr.deixas_removidas:
        console.print(f"  {tr.deixas_removidas} deixa(s) de CTA removida(s)")
    if tr.correcoes_aplicadas:
        console.print("")
        console.print("  Correcoes aplicadas:")
        for regra, n in tr.correcoes_aplicadas.most_common():
            console.print(f"    {regra}  ({n}x)")
    console.print("")
    console.print(f"  Planilha: [bold]{escrito}[/bold]")


@app.command()
def buscar(
    termo: Annotated[str, typer.Argument(help="Texto a procurar na captacao")],
    indice: Annotated[Path | None, typer.Option("--indice", help="Caminho do indice.json")] = None,
    so_bons: Annotated[
        bool, typer.Option("--so-bons", help="Apenas takes marcados como bons")
    ] = False,
    config: Annotated[Path | None, typer.Option("--config")] = None,
) -> None:
    """Procura um trecho falado em toda a captacao indexada."""
    from .indexer import INDEX_FILENAME, DecupagemIndex, search, timecode_at

    cfg = load_config(config)
    path = indice or (cfg.resolved_decupagem_dir() / INDEX_FILENAME)
    try:
        index = DecupagemIndex.load(path)
    except FileNotFoundError as exc:
        console.print(f"[red]Erro:[/red] {exc}")
        raise typer.Exit(1) from exc

    hits = search(index, termo, only_good=so_bons)
    if not hits:
        console.print(f'[yellow]Nada encontrado para[/yellow] "{termo}"')
        raise typer.Exit(1)

    table = Table(show_header=True, header_style="bold")
    table.add_column("Clipe")
    table.add_column("Timecode")
    table.add_column("Trecho")
    for clip, seg in hits[:200]:
        text = seg.text
        if len(text) > 90:
            i = text.lower().find(termo.lower())
            start = max(0, i - 35)
            text = ("..." if start else "") + text[start : start + 90] + "..."
        table.add_row(clip.metadata.filename, timecode_at(clip.metadata, seg.start), text)
    console.print(table)
    console.print(f"\n  [bold]{len(hits)}[/bold] ocorrencia(s) em {len(index.clips)} clipes")
    if len(hits) > 200:
        console.print("  [dim](mostrando as 200 primeiras)[/dim]")


@app.command()
def models(
    baixar_diarizacao: Annotated[
        bool,
        typer.Option("--baixar-diarizacao", help="Baixa os modelos que separam quem fala (~33 MB)"),
    ] = False,
    config: Annotated[Path | None, typer.Option("--config")] = None,
) -> None:
    """Lista os modelos ja baixados e o espaco que ocupam."""
    import os

    from .diarize import download_models, model_paths

    cfg_local = load_config(config)

    if baixar_diarizacao:
        try:
            pasta = download_models(cfg_local, on_status=lambda m: console.print(f"  {m}"))
        except OSError as exc:
            console.print(f"[red]Falha no download:[/red] {exc}")
            raise typer.Exit(1) from exc
        console.print(f"\n[green]Pronto.[/green] Modelos em {pasta}")
        console.print("Use com: [bold]braw-transcribe indexar <pasta> --locutores 2[/bold]")
        return

    seg, emb = model_paths(cfg_local)
    if seg.is_file() and emb.is_file():
        tamanho = sum(p.stat().st_size for p in (seg, emb))
        console.print(f"Diarizacao: [green]instalada[/green] ({tamanho / 1024**2:.0f} MB)")
    else:
        console.print("Diarizacao: [yellow]nao instalada[/yellow] — models --baixar-diarizacao")

    hf_home = os.environ.get("HF_HOME")
    hub = Path(hf_home) / "hub" if hf_home else Path.home() / ".cache" / "huggingface" / "hub"
    if not hub.is_dir():
        console.print(f"[yellow]Nenhum modelo baixado ainda.[/yellow] ({hub})")
        return

    table = Table(show_header=True, header_style="bold")
    table.add_column("Modelo")
    table.add_column("Tamanho", justify="right")
    total = 0
    for d in sorted(hub.glob("models--*")):
        size = sum(f.stat().st_size for f in d.rglob("*") if f.is_file())
        total += size
        table.add_row(d.name.replace("models--", "").replace("--", "/"), f"{size / 1024**3:.2f} GB")
    console.print(table)
    console.print(f"\nTotal: [bold]{total / 1024**3:.2f} GB[/bold] em {hub}")


@app.command()
def bench(
    referencia: Annotated[Path, typer.Argument(help="Pasta com os gabaritos")],
    config: Annotated[Path | None, typer.Option("--config")] = None,
) -> None:
    """Roda o bake-off de WER entre os backends."""
    _not_yet("Fase 4")


@app.command()
def cache(
    clear: Annotated[bool, typer.Option("--clear", help="Apaga o cache")] = False,
    config: Annotated[Path | None, typer.Option("--config")] = None,
) -> None:
    """Mostra ou limpa o cache de resultados intermediarios."""
    import shutil

    cfg = load_config(config)
    cache_dir = cfg.performance.resolved_cache_dir()
    if not cache_dir.is_dir():
        console.print(f"[yellow]Cache vazio.[/yellow] ({cache_dir.resolve()})")
        return

    entries = [d for d in cache_dir.iterdir() if d.is_dir()]
    total = sum(f.stat().st_size for f in cache_dir.rglob("*") if f.is_file())

    if clear:
        shutil.rmtree(cache_dir)
        console.print(
            f"[green]Cache apagado:[/green] {len(entries)} entrada(s), {total / 1024**2:.1f} MB"
        )
        return

    console.print(
        f"Cache: [bold]{len(entries)}[/bold] entrada(s), "
        f"[bold]{total / 1024**2:.1f} MB[/bold] em {cache_dir.resolve()}"
    )


if __name__ == "__main__":
    app()
