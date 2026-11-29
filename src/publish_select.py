import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.monitor import format_duration, get_resource_snapshot, track_step
from src.publisher import publish_cuts


def _load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def _build_cuts_index(temp_dir: Path) -> dict[str, dict[str, Any]]:
    """Mapeia o stem do vídeo renderizado para o metadado correspondente em *_cuts.json."""
    index: dict[str, dict[str, Any]] = {}
    for cuts_file in sorted(temp_dir.glob("*_cuts.json")):
        stem_base = cuts_file.name.removesuffix("_cuts.json")
        cuts_list = _load_json(cuts_file, [])
        if not isinstance(cuts_list, list):
            continue
        for i, cut in enumerate(cuts_list, start=1):
            if not isinstance(cut, dict):
                continue
            for key in (
                f"{stem_base}_corte_{i:02d}",
                f"{stem_base}_corte_{i}",
                f"{stem_base}_cut_{i:02d}",
                f"{stem_base}_short_{i:02d}",
                f"{stem_base}_{i:02d}",
                f"{stem_base}_cut_{i}",
            ):
                index[key] = cut
    return index


def _is_already_published(vid: Path, published_map: dict[str, Any]) -> bool:
    resolved_key = str(vid.resolve())
    if resolved_key in published_map or str(vid) in published_map or vid.name in published_map:
        return True
    for logged_key in published_map:
        try:
            if Path(logged_key).name == vid.name and Path(logged_key).resolve() == vid.resolve():
                return True
        except OSError:
            continue
    return False


def _parse_selection(raw: str, max_items: int) -> list[int]:
    raw = raw.strip().lower()
    if not raw or raw in {"q", "sair", "exit", "0"}:
        return []
    if raw in {"all", "todos", "*"}:
        return list(range(1, max_items + 1))

    selected: list[int] = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            start_s, end_s = part.split("-", 1)
            start_s, end_s = start_s.strip(), end_s.strip()
            if not (start_s.isdigit() and end_s.isdigit()):
                continue
            start_i, end_i = int(start_s), int(end_s)
            if start_i > end_i:
                continue
            for idx in range(start_i, end_i + 1):
                if 1 <= idx <= max_items and idx not in selected:
                    selected.append(idx)
        else:
            if not part.isdigit():
                continue
            idx = int(part)
            if 1 <= idx <= max_items and idx not in selected:
                selected.append(idx)
    return selected


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Radar Cognitivo — Seleção interativa de vídeos renderizados para publicação."
    )
    parser.add_argument("--output-dir", type=Path, default=Path("output"))
    parser.add_argument("--temp-dir", type=Path, default=Path("temp"))
    parser.add_argument(
        "--privacy",
        type=str,
        default="private",
        choices=["public", "unlisted", "private"],
        help="Visibilidade no YouTube (padrão: unlisted)",
    )
    parser.add_argument("--playlist-id", type=str, default=None, help="ID da playlist (opcional)")
    parser.add_argument("--source-url", type=str, default=None, help="URL do episódio original (opcional)")
    args = parser.parse_args()

    t0 = time.perf_counter()
    print(f"[Radar Cognitivo — Seleção] Início | {get_resource_snapshot()}", flush=True)

    videos = sorted(args.output_dir.glob("*.mp4"))
    if not videos:
        print(f"Nenhum vídeo .mp4 encontrado em {args.output_dir}/.", flush=True)
        return

    published_data = _load_json(args.temp_dir / "published_log.json", {})
    published_map = published_data.get("published", {}) if isinstance(published_data, dict) else {}
    cuts_index = _build_cuts_index(args.temp_dir)

    print(f"\nVídeos disponíveis em {args.output_dir}/:\n")
    for idx, vid in enumerate(videos, start=1):
        meta = cuts_index.get(vid.stem, {})
        title = meta.get("title") or meta.get("titulo") or vid.stem
        size_mb = vid.stat().st_size / (1024 * 1024)
        already = _is_already_published(vid, published_map)
        status_tag = "[JÁ PUBLICADO]" if already else "[PENDENTE]"
        print(f"  [{idx}] {status_tag} {vid.name} ({size_mb:.1f} MB)")
        print(f"      Título: {title}")

    print("\nDigite os números dos vídeos para publicar (ex.: 1 ou 1,3 ou 2-4), 'todos' ou '0' para sair:")
    choice = input("> ")
    indices = _parse_selection(choice, len(videos))
    if not indices:
        print("Nenhum vídeo selecionado. Encerrando.", flush=True)
        return

    chosen_files: list[str] = []
    chosen_cuts: list[dict[str, Any]] = []
    for idx in indices:
        vid = videos[idx - 1]
        meta = cuts_index.get(vid.stem) or {
            "title": vid.stem.replace("_", " "),
            "description": "",
            "tags": ["inteligencia artificial", "humanidade", "neurociencia", "tecnologia"],
        }
        chosen_files.append(str(vid))
        chosen_cuts.append(meta)

    with track_step("Publicação Seletiva", f"quantidade={len(chosen_files)}, privacy={args.privacy}"):
        published = publish_cuts(
            video_files=chosen_files,
            cuts=chosen_cuts,
            privacy_status=args.privacy,
            schedule_interval_hours=0.0,
            source_url=args.source_url,
            playlist_id=args.playlist_id,
            log_path=args.temp_dir / "published_log.json",
        )

    print(
        f"[Radar Cognitivo — Seleção] {len(published)} vídeo(s) publicado(s) em "
        f"{format_duration(time.perf_counter() - t0)} | {get_resource_snapshot()}",
        flush=True,
    )


if __name__ == "__main__":
    main()
