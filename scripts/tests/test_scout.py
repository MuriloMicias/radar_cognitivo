import sys
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.monitor import format_duration, get_resource_snapshot
from src.scout import discover_topics


def main() -> None:
    t0 = time.perf_counter()
    print(f"[Teste Scout] Início | {get_resource_snapshot()}", flush=True)

    candidates = discover_topics(
        per_query=5,
        min_duration_sec=600,   # mínimo 10 min
        max_duration_sec=7200,  # máximo 120 min
        allow_unknown_duration=True,
    )

    print(f"\nCandidatos encontrados ({len(candidates)}):")
    for c in candidates:
        dur = c.get("duration_human") or ("desconhecida" if c.get("duration_unknown") else "N/A")
        print(f" - [{dur}] {c.get('title')} | {c.get('channel')} | {c.get('url')}")

    print(
        f"\n[Teste Scout] Concluído em {format_duration(time.perf_counter() - t0)} "
        f"| {get_resource_snapshot()}",
        flush=True,
    )


if __name__ == "__main__":
    main()