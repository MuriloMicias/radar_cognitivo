from pathlib import Path
from typing import Any
import yt_dlp


def download_episode(url: str, output_dir: Path, audio_only: bool = False) -> dict[str, Any]:
    """Baixa um episódio de vídeo ou áudio para a pasta temporária e retorna metadados."""
    output_dir.mkdir(parents=True, exist_ok=True)
    outtmpl = str(output_dir / "%(id)s.%(ext)s")

    if audio_only:
        ydl_opts: dict[str, Any] = {
            "format": "bestaudio/best",
            "outtmpl": outtmpl,
            "postprocessors": [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "192",
                }
            ],
            "quiet": True,
            "no_warnings": True,
        }
    else:
        ydl_opts = {
            "format": "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
            "outtmpl": outtmpl,
            "merge_output_format": "mp4",
            "quiet": True,
            "no_warnings": True,
        }

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        video_id = info.get("id", "episodio")
        title = info.get("title", "Sem titulo")
        duration = info.get("duration", 0)

    ext = "mp3" if audio_only else "mp4"
    file_path = output_dir / f"{video_id}.{ext}"

    if not file_path.exists():
        matches = list(output_dir.glob(f"{video_id}.*"))
        if matches:
            file_path = matches[0]
        else:
            raise FileNotFoundError(f"Arquivo baixado não encontrado para o ID {video_id}")

    return {
        "id": video_id,
        "title": title,
        "duration": duration,
        "file_path": str(file_path),
    }