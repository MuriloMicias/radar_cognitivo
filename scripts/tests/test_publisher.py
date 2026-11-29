import glob
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.monitor import format_duration, get_resource_snapshot
from src.publisher import publish_cuts


def main() -> None:
    t0 = time.perf_counter()
    print(f"[Teste Publicação Diária] Início | {get_resource_snapshot()}", flush=True)

    video_files = sorted(glob.glob(str(ROOT_DIR / "output/*.mp4")))
    if not video_files:
        raise FileNotFoundError("Nenhum .mp4 encontrado em output/")

    cuts_files = sorted(glob.glob(str(ROOT_DIR / "temp/*_cuts.json")))
    cuts = json.loads(Path(cuts_files[-1]).read_text(encoding="utf-8")) if cuts_files else []

    published = publish_cuts(
        video_files=video_files,
        cuts=cuts,
        privacy_status="private",
        schedule_interval_hours=24.0,  # 1 vídeo por dia às 18h00 BRT
        schedule_hour_brt=18,
        source_url="https://www.youtube.com/watch?v=ZZLHX7HZaHs",
    )

    brt = timezone(timedelta(hours=-3))
    print(f"\nVídeos processados ({len(published)}):")
    for item in published:
        pub_utc = item.get("publish_at")
        if pub_utc:
            dt_brt = (
                datetime.strptime(pub_utc, "%Y-%m-%dT%H:%M:%SZ")
                .replace(tzinfo=timezone.utc)
                .astimezone(brt)
            )
            when_str = dt_brt.strftime("%d/%m/%Y às %H:%M (BRT)")
        else:
            when_str = str(item.get("privacy_status"))
        print(f" - {item.get('title')} | {when_str} | {item.get('url')}")

    print(
        f"\n[Teste Publicação Diária] Concluído em {format_duration(time.perf_counter() - t0)} "
        f"| {get_resource_snapshot()}",
        flush=True,
    )


if __name__ == "__main__":
    main()
