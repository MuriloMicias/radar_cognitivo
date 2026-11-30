import argparse
import json
import time
from pathlib import Path
from typing import Any

from src.curator import curate_cuts
from src.downloader import download_episode
from src.editor import render_cuts
from src.monitor import format_duration, get_resource_snapshot, track_step
from src.publisher import publish_cuts
from src.scout import (
    DEFAULT_MAX_DURATION_SEC,
    DEFAULT_MIN_DURATION_SEC,
    discover_topics,
)
from src.transcriber import transcribe_media


def _load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _find_latest_transcript(temp_dir: Path) -> Path | None:
    files = sorted(temp_dir.glob("*_transcript.json"))
    return files[-1] if files else None


def _resolve_transcript_path(tx_result) -> Path:
    if isinstance(tx_result, (str, Path)):
        return Path(tx_result)

    if isinstance(tx_result, dict):
        for key in ("transcript_path", "output_path", "path", "file_path", "json_path"):
            val = tx_result.get(key)
            if val:
                return Path(val)

        source_file = tx_result.get("source_file")
        if source_file:
            src = Path(source_file)
            candidate = src.parent / f"{src.stem}_transcript.json"
            if candidate.exists():
                return candidate
            temp_candidate = Path("temp") / f"{src.stem}_transcript.json"
            if temp_candidate.exists():
                return temp_candidate

    raise KeyError(
        f"Chave de caminho não encontrada no retorno de transcribe_media: "
        f"{list(tx_result.keys()) if isinstance(tx_result, dict) else type(tx_result).__name__}"
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Radar Cognitivo — Pipeline de produção de Shorts (9:16) sobre IA e humanidade."
    )
    parser.add_argument(
        "--interactive",
        action="store_true",
        help="Abre o menu interativo por etapas no terminal",
    )
    parser.add_argument("--url", type=str, default=None, help="URL específica do episódio de origem")
    parser.add_argument(
        "--auto-discover",
        action="store_true",
        help="Usa o módulo scout para descobrir um episódio inédito (10 a 160 min)",
    )
    parser.add_argument(
        "--scout-only",
        action="store_true",
        help="Apenas lista os episódios candidatos sem descarregar, transcrever ou publicar.",
    )
    parser.add_argument(
        "--transcript",
        type=str,
        default=None,
        help="Caminho para um *_transcript.json existente (opcional)",
    )
    parser.add_argument("--temp-dir", type=Path, default=Path("temp"), help="Diretório temporário")
    parser.add_argument("--output-dir", type=Path, default=Path("output"), help="Diretório de saída")
    parser.add_argument("--min-sec", type=int, default=25, help="Duração mínima de cada Short (s)")
    parser.add_argument("--max-sec", type=int, default=60, help="Duração máxima de cada Short (s)")
    parser.add_argument("--max-cuts", type=int, default=5, help="Número máximo de vídeos por episódio")
    parser.add_argument(
        "--model",
        type=str,
        default="gemini-3.1-flash-lite",
        help="Modelo Gemini para curadoria",
    )
    parser.add_argument(
        "--topic-focus",
        type=str,
        default=(
            "interação entre inteligência artificial e a humanidade "
            "(neurociência, impacto humano, consciência, ética, autonomia, cultura e adaptação humana)"
        ),
        help="Foco temático prioritário da curadoria",
    )
    parser.add_argument(
        "--overwrite-cuts",
        action="store_true",
        help="Ignora cache *_cuts.json e gera nova curadoria",
    )
    parser.add_argument(
        "--skip-publish",
        action="store_true",
        help="Executa até a renderização em output/ sem enviar ao YouTube",
    )
    parser.add_argument(
        "--privacy",
        type=str,
        default="private",
        choices=["public", "unlisted", "private"],
        help="Status de privacidade inicial no YouTube (padrão: private)",
    )
    parser.add_argument(
        "--schedule-hours",
        type=float,
        default=0.0,
        help="Intervalo em horas entre publicações (0 = publicação direta sem agendamento)",
    )
    parser.add_argument(
        "--schedule-hour-brt",
        type=int,
        default=18,
        help="Hora de referência no fuso de Brasília quando --schedule-hours > 0",
    )
    parser.add_argument(
        "--playlist-id",
        type=str,
        default=None,
        help="ID da playlist no YouTube (opcional)",
    )
    parser.add_argument(
        "--cleanup-raw-video",
        action="store_true",
        help="Remove o .mp4 bruto de temp/ após renderizar os Shorts (economiza espaço no WSL)",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    if args.interactive:
        from src.cli_menu import run_interactive_menu

        run_interactive_menu(
            temp_dir=args.temp_dir,
            output_dir=args.output_dir,
            default_model=args.model,
        )
        return

    pipeline_t0 = time.perf_counter()

    args.temp_dir.mkdir(parents=True, exist_ok=True)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    print(f"[Radar Cognitivo v1] Início | {get_resource_snapshot()}", flush=True)

    with track_step("Pipeline Produção v1", f"max_cuts={args.max_cuts}, auto={args.auto_discover}"):
        source_url = args.url
        candidates: list[dict[str, Any]] = []

        # 0. Descoberta automática de episódio se --auto-discover ou --scout-only estiver ativo
        if not source_url and (args.auto_discover or args.scout_only):
            candidates = discover_topics(
                per_query=5,
                min_duration_sec=DEFAULT_MIN_DURATION_SEC,
                max_duration_sec=DEFAULT_MAX_DURATION_SEC,
                allow_unknown_duration=True,
                temp_dir=args.temp_dir,
            )
            if not candidates:
                print("[Radar Cognitivo v1] Nenhum candidato inédito encontrado pelo scout.", flush=True)
                return

            if args.scout_only:
                print(f"\n[Radar Cognitivo v1] {len(candidates)} candidato(s) encontrado(s):\n", flush=True)
                for idx, item in enumerate(candidates, start=1):
                    dur = item.get("duration_human") or "duração N/D"
                    channel = item.get("channel") or "canal N/D"
                    print(f"  [{idx}] {item.get('title')} [{dur}] — {channel}")
                    print(f"      URL: {item.get('url')}")
                return

            chosen = candidates[0]
            source_url = chosen["url"]
            print(
                f"[Radar Cognitivo v1] Episódio selecionado: '{chosen.get('title')}' "
                f"[{chosen.get('duration_human') or 'duração N/A'}] -> {source_url}",
                flush=True,
            )

        # 1. Transcrição (existente ou via download + faster-whisper)
        if args.transcript:
            transcript_path = Path(args.transcript)
        elif not source_url and _find_latest_transcript(args.temp_dir) is not None:
            transcript_path = _find_latest_transcript(args.temp_dir)  # type: ignore[assignment]
            print(f"[Radar Cognitivo v1] Usando transcrição em cache: {transcript_path}", flush=True)
        else:
            if not source_url:
                raise ValueError(
                    "Informe --url, --auto-discover ou --transcript (ou tenha um *_transcript.json em temp/)."
                )
            media = download_episode(source_url, args.temp_dir, audio_only=True)
            tx_result = transcribe_media(media["file_path"], args.temp_dir)
            transcript_path = _resolve_transcript_path(tx_result)

        transcript_data = _load_json(transcript_path)
        raw_source = transcript_data.get("source_file") or transcript_path.stem.removesuffix("_transcript")
        stem = Path(str(raw_source)).stem

        # 2. Curadoria focada em IA e humanidade
        cuts = curate_cuts(
            transcript_data=transcript_data,
            output_dir=args.temp_dir,
            min_sec=args.min_sec,
            max_sec=args.max_sec,
            max_cuts=args.max_cuts,
            model_name=args.model,
            topic_focus=args.topic_focus,
            overwrite=args.overwrite_cuts,
        )

        if not cuts:
            print("[Radar Cognitivo v1] Nenhum segmento válido selecionado. Encerrando.", flush=True)
            return

        # 3. Vídeo fonte para recorte 9:16
        video_file = args.temp_dir / f"{stem}.mp4"
        if not video_file.exists():
            if not source_url:
                raise FileNotFoundError(
                    f"Vídeo bruto {video_file} não encontrado em {args.temp_dir}. Passe --url."
                )
            video_media = download_episode(source_url, args.temp_dir, audio_only=False)
            video_file = Path(video_media["file_path"])

        # 4. Edição vertical 1080x1920 + gancho + legendas ASS
        rendered_files = render_cuts(
            video_path=str(video_file),
            transcript_data=transcript_data,
            cuts=cuts,
            output_dir=args.output_dir,
            temp_dir=args.temp_dir,
        )

        # Limpeza opcional do .mp4 bruto pesado
        if args.cleanup_raw_video and video_file.exists():
            video_file.unlink()
            print(f"[Radar Cognitivo v1] Vídeo bruto removido de temp/: {video_file.name}", flush=True)

        # 5. Publicação no canal Radar Cognitivo (@radarcognitivo.evolution_lab)
        if args.skip_publish:
            print("[Radar Cognitivo v1] --skip-publish ativo: upload ignorado.", flush=True)
        else:
            published = publish_cuts(
                video_files=rendered_files,
                cuts=cuts,
                privacy_status=args.privacy,
                schedule_interval_hours=args.schedule_hours,
                schedule_hour_brt=args.schedule_hour_brt,
                source_url=source_url,
                playlist_id=args.playlist_id,
            )
            print(f"[Radar Cognitivo v1] Vídeos publicados: {len(published)}", flush=True)

    print(
        f"[Radar Cognitivo v1] Concluído em {format_duration(time.perf_counter() - pipeline_t0)} "
        f"| {get_resource_snapshot()}",
        flush=True,
    )


if __name__ == "__main__":
    main()