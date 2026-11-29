import json
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.monitor import format_duration, get_resource_snapshot, track_step


DEFAULT_MIN_DURATION_SEC = 600    # 10 minutos
DEFAULT_MAX_DURATION_SEC = 7200   # 120 minutos (2h)

DEFAULT_QUERIES = [
    "inteligencia artificial e humanidade podcast",
    "futuro da humanidade inteligencia artificial neurociencia",
    "etica autonomia humana inteligencia artificial entrevista",
]


def _load_seen(seen_path: Path) -> set[str]:
    if not seen_path.exists():
        return set()
    data = json.loads(seen_path.read_text(encoding="utf-8"))
    return set(data.get("seen_urls", []))


def _save_seen(seen_path: Path, seen_urls: set[str]) -> None:
    seen_path.parent.mkdir(parents=True, exist_ok=True)
    seen_path.write_text(
        json.dumps({"seen_urls": sorted(seen_urls)}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _passes_duration_filter(
    duration_sec: Any,
    min_duration_sec: int | None,
    max_duration_sec: int | None,
    allow_unknown_duration: bool = True,
) -> tuple[bool, bool]:
    """
    Retorna (aprovado, duracao_desconhecida).
    """
    if duration_sec is None:
        return (allow_unknown_duration, True)

    try:
        dur = float(duration_sec)
    except (TypeError, ValueError):
        return (allow_unknown_duration, True)

    if min_duration_sec is not None and dur < min_duration_sec:
        return (False, False)
    if max_duration_sec is not None and dur > max_duration_sec:
        return (False, False)

    return (True, False)


def search_youtube_candidates(
    query: str,
    limit: int = 5,
    min_duration_sec: int | None = 600,
    max_duration_sec: int | None = 7200,
    allow_unknown_duration: bool = True,
) -> list[dict[str, Any]]:
    """Busca metadados de vídeos no YouTube sem baixar mídia e aplica filtro de duração."""
    cmd = [
        "yt-dlp",
        "--dump-single-json",
        "--flat-playlist",
        "--no-warnings",
        f"ytsearch{limit}:{query}",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
    payload = json.loads(proc.stdout)
    entries = payload.get("entries", []) or []

    results: list[dict[str, Any]] = []
    for item in entries:
        vid_id = item.get("id")
        url = item.get("url") or (f"https://www.youtube.com/watch?v={vid_id}" if vid_id else None)
        if not url:
            continue

        raw_duration = item.get("duration")
        passed, unknown_dur = _passes_duration_filter(
            duration_sec=raw_duration,
            min_duration_sec=min_duration_sec,
            max_duration_sec=max_duration_sec,
            allow_unknown_duration=allow_unknown_duration,
        )
        if not passed:
            continue

        duration_int = int(float(raw_duration)) if isinstance(raw_duration, (int, float)) else None

        results.append(
            {
                "title": str(item.get("title") or "").strip(),
                "url": url,
                "channel": str(item.get("uploader") or item.get("channel") or "").strip(),
                "duration_sec": duration_int,
                "duration_human": format_duration(float(duration_int)) if duration_int is not None else None,
                "duration_unknown": unknown_dur,
                "source_query": query,
            }
        )
    return results


def discover_topics(
    queries: list[str] | None = None,
    per_query: int = 5,
    min_duration_sec: int | None = 600,
    max_duration_sec: int | None = 7200,
    allow_unknown_duration: bool = True,
    temp_dir: Path = Path("temp"),
    candidates_path: Path = Path("temp/radar_candidates.json"),
    seen_path: Path = Path("temp/radar_seen.json"),
) -> list[dict[str, Any]]:
    """Coleta novos candidatos filtrados por duração evitando URLs já vistas."""
    active_queries = queries or DEFAULT_QUERIES
    seen_urls = _load_seen(seen_path)
    fresh_candidates: list[dict[str, Any]] = []
    filtered_out = 0

    t0 = time.perf_counter()
    with track_step(
        "Monitoramento YouTube",
        f"queries={len(active_queries)}, dur=[{min_duration_sec}s..{max_duration_sec}s]",
    ):
        for q in active_queries:
            try:
                cmd = [
                    "yt-dlp",
                    "--dump-single-json",
                    "--flat-playlist",
                    "--no-warnings",
                    f"ytsearch{per_query}:{q}",
                ]
                proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
                entries = (json.loads(proc.stdout).get("entries") or [])
            except Exception as exc:
                print(f"[Radar] Aviso na busca '{q}': {exc}", flush=True)
                continue

            for item in entries:
                vid_id = item.get("id")
                url = item.get("url") or (f"https://www.youtube.com/watch?v={vid_id}" if vid_id else None)
                if not url or url in seen_urls:
                    continue

                raw_duration = item.get("duration")
                passed, unknown_dur = _passes_duration_filter(
                    duration_sec=raw_duration,
                    min_duration_sec=min_duration_sec,
                    max_duration_sec=max_duration_sec,
                    allow_unknown_duration=allow_unknown_duration,
                )
                if not passed:
                    filtered_out += 1
                    continue

                seen_urls.add(url)
                duration_int = int(float(raw_duration)) if isinstance(raw_duration, (int, float)) else None
                fresh_candidates.append(
                    {
                        "title": str(item.get("title") or "").strip(),
                        "url": url,
                        "channel": str(item.get("uploader") or item.get("channel") or "").strip(),
                        "duration_sec": duration_int,
                        "duration_human": (
                            format_duration(float(duration_int)) if duration_int is not None else None
                        ),
                        "duration_unknown": unknown_dur,
                        "source_query": q,
                        "discovered_at": datetime.now(timezone.utc).isoformat(),
                    }
                )

        _save_seen(seen_path, seen_urls)
        temp_dir.mkdir(parents=True, exist_ok=True)
        candidates_path.write_text(
            json.dumps(fresh_candidates, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    print(
        f"[Radar] {len(fresh_candidates)} aprovados | {filtered_out} fora da duração "
        f"({format_duration(time.perf_counter() - t0)}) | {get_resource_snapshot()}",
        flush=True,
    )
    return fresh_candidates