import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import glob
import json
import time
from pathlib import Path
from src.curator import curate_cuts
from src.monitor import format_duration, get_resource_snapshot

t0 = time.perf_counter()
print(f"[Teste Curadoria] Início | {get_resource_snapshot()}", flush=True)

transcript_files = sorted(glob.glob("temp/*_transcript.json"))
if not transcript_files:
    raise FileNotFoundError("Nenhum *_transcript.json encontrado em temp/")

transcript_file = transcript_files[-1]
with open(transcript_file, "r", encoding="utf-8") as f:
    data = json.load(f)

cortes = curate_cuts(data, Path("temp"), min_sec=25, max_sec=60, max_cuts=5)
print(f"\nTotal de cortes selecionados: {len(cortes)}", flush=True)

for i, c in enumerate(cortes, 1):
    inicio = c["inicio"]
    fim = c["fim"]
    print(f"\n--- Corte {i} ({inicio}s -> {fim}s) ---")
    print("Título:", c.get("titulo"))
    print("Gancho:", c.get("gancho"))
    print("Motivo:", c.get("motivo"))

print(f"\n[Teste Curadoria] Tempo total: {format_duration(time.perf_counter() - t0)} | {get_resource_snapshot()}", flush=True)