import json
import math
import subprocess
import time
from pathlib import Path
from typing import Any
from faster_whisper import WhisperModel


def _format_duration(seconds: float) -> str:
    total_sec = max(0, int(round(seconds)))
    mins, secs = divmod(total_sec, 60)
    hours, mins = divmod(mins, 60)
    if hours > 0:
        return f"{hours}h {mins:02d}m {secs:02d}s"
    return f"{mins:02d}m {secs:02d}s"


def _get_duration_seconds(source_path: Path) -> float:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(source_path),
    ]
    out = subprocess.check_output(cmd, text=True).strip()
    return float(out)


def _extract_chunk_wav(source_path: Path, chunk_path: Path, start_sec: float, duration_sec: float) -> None:
    cmd = [
        "ffmpeg",
        "-y",
        "-ss",
        str(start_sec),
        "-t",
        str(duration_sec),
        "-i",
        str(source_path),
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
        str(chunk_path),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def transcribe_media(
    media_path: str,
    cache_dir: Path,
    language: str = "pt",
    model_size: str = "base",
    device: str = "cpu",
    compute_type: str = "int8",
    chunk_seconds: int = 900,
) -> dict[str, Any]:
    """Transcreve o arquivo em blocos exibindo progresso, tempo decorrido e ETA."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    source_path = Path(media_path)
    transcript_path = cache_dir / f"{source_path.stem}_transcript.json"

    if transcript_path.exists():
        with transcript_path.open("r", encoding="utf-8") as f:
            return json.load(f)

    process_start = time.perf_counter()
    total_duration = _get_duration_seconds(source_path)
    num_chunks = max(1, math.ceil(total_duration / chunk_seconds))

    print(
        f"[Transcrição] Áudio: {_format_duration(total_duration)} | "
        f"Blocos: {num_chunks} ({chunk_seconds}s cada) | Modelo: {model_size}"
    )

    model = WhisperModel(model_size, device=device, compute_type=compute_type)
    segments: list[dict[str, Any]] = []
    detected_language = language

    for idx in range(num_chunks):
        chunk_start = time.perf_counter()
        offset = float(idx * chunk_seconds)
        remaining = max(0.0, total_duration - offset)
        win_duration = min(float(chunk_seconds), remaining)
        if win_duration <= 0:
            break

        chunk_wav = cache_dir / f"{source_path.stem}_chunk_{idx}.wav"
        _extract_chunk_wav(source_path, chunk_wav, offset, win_duration)

        try:
            segments_iter, info = model.transcribe(
                str(chunk_wav),
                language=language,
                vad_filter=True,
                beam_size=1,
            )
            if idx == 0 and info.language:
                detected_language = info.language

            for seg in segments_iter:
                segments.append(
                    {
                        "start": round(float(seg.start) + offset, 2),
                        "end": round(float(seg.end) + offset, 2),
                        "text": seg.text.strip(),
                    }
                )
        finally:
            if chunk_wav.exists():
                chunk_wav.unlink()

        done_chunks = idx + 1
        pct = (done_chunks / num_chunks) * 100
        chunk_elapsed = time.perf_counter() - chunk_start
        total_elapsed = time.perf_counter() - process_start
        avg_per_chunk = total_elapsed / done_chunks
        eta_seconds = avg_per_chunk * (num_chunks - done_chunks)

        print(
            f"[Transcrição] Bloco {done_chunks}/{num_chunks} ({pct:.0f}%) concluído em "
            f"{_format_duration(chunk_elapsed)} | Decorrido: {_format_duration(total_elapsed)} | "
            f"ETA: {_format_duration(eta_seconds)}"
        )

    payload = {
        "source_file": str(source_path),
        "language": detected_language,
        "duration": round(total_duration, 2),
        "segments": segments,
    }

    with transcript_path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    total_time = time.perf_counter() - process_start
    print(f"[Transcrição] Finalizada em {_format_duration(total_time)} ({len(segments)} segmentos).")
    return payload