import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import glob
import json
import time
from pathlib import Path
from src.downloader import download_episode
from src.editor import render_cuts
from src.monitor import format_duration, get_resource_snapshot

URL = "https://www.youtube.com/watch?v=ZZLHX7HZaHs"

t0 = time.perf_counter()
print(f"[Teste Editor] Início | {get_resource_snapshot()}", flush=True)

transcript_files = sorted(glob.glob("temp/*_transcript.json"))
if not transcript_files:
    raise FileNotFoundError("Nenhum *_transcript.json encontrado em temp/")

transcript_path = Path(transcript_files[-1])
stem = transcript_path.stem.replace("_transcript", "")
cuts_path = Path("temp") / f"{stem}_cuts.json"

if not cuts_path.exists():
    raise FileNotFoundError(f"Arquivo de cortes não encontrado: {cuts_path}")

with transcript_path.open("r", encoding="utf-8") as f:
    transcript_data = json.load(f)

with cuts_path.open("r", encoding="utf-8") as f:
    cuts = json.load(f)

video_file = Path("temp") / f"{stem}.mp4"
if not video_file.exists():
    media = download_episode(URL, Path("temp"), audio_only=False)
    video_file = Path(media["file_path"])

outputs = render_cuts(
    video_path=str(video_file),
    transcript_data=transcript_data,
    cuts=cuts,
    output_dir=Path("output"),
    temp_dir=Path("temp"),
)

print(f"\nVídeos gerados ({len(outputs)}):")
for path in outputs:
    print(" -", path)

print(f"\n[Teste Editor] Tempo total: {format_duration(time.perf_counter() - t0)} | {get_resource_snapshot()}", flush=True)