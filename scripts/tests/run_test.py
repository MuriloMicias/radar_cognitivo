import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import time
from pathlib import Path
from src.downloader import download_episode
from src.transcriber import transcribe_media

BASE_DIR = Path(__file__).resolve().parent
TEMP_DIR = BASE_DIR / "temp"

URL = "COLE_AQUI_A_URL_DO_VIDEO"

t0 = time.perf_counter()
media = download_episode(URL, TEMP_DIR, audio_only=True)
t_dl = time.perf_counter() - t0
print(f"Baixado: {media['title']} | Duração: {media['duration']}s | Tempo download: {t_dl:.1f}s")

transcript = transcribe_media(
    media_path=media["file_path"],
    cache_dir=TEMP_DIR,
    language="pt",
    model_size="base",
    device="cpu",
    compute_type="int8",
    chunk_seconds=900,
)
print("Total de segmentos:", len(transcript["segments"]))
print("Primeiros 3 trechos:", transcript["segments"][:3])
print(f"Tempo total do pipeline de teste: {time.perf_counter() - t0:.1f}s")
