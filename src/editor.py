import subprocess
import time
from pathlib import Path
from typing import Any

from src.monitor import format_duration, get_resource_snapshot, track_step


def _format_ass_time(seconds: float) -> str:
    """Converte segundos relativos ao trecho para formato ASS (H:MM:SS.cc)."""
    clamped = max(0.0, seconds)
    hours = int(clamped // 3600)
    rem = clamped % 3600
    mins = int(rem // 60)
    secs = int(rem % 60)
    centis = int(round((rem - int(rem)) * 100))
    if centis == 100:
        secs += 1
        centis = 0
    return f"{hours}:{mins:02d}:{secs:02d}.{centis:02d}"


def _build_ass_subtitles(
    segments: list[dict[str, Any]],
    cut_start: float,
    cut_end: float,
    hook_text: str,
    ass_path: Path,
) -> None:
    """Gera arquivo .ass com gancho inicial e legendas alinhadas ao início do trecho."""
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,DejaVu Sans,54,&H00FFFFFF,&H0000FFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,4,2,2,60,60,360,1
Style: Hook,DejaVu Sans,58,&H0000E5FF,&H0000FFFF,&H00000000,&H99000000,-1,0,0,0,100,100,0,0,3,3,0,8,70,70,220,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    events: list[str] = []
    cut_duration = max(0.0, cut_end - cut_start)

    clean_hook = hook_text.replace("\n", " ").replace("{", "").replace("}", "").strip()
    if clean_hook:
        hook_end = min(3.5, cut_duration)
        if hook_end > 0.2:
            events.append(
                f"Dialogue: 1,{_format_ass_time(0.0)},{_format_ass_time(hook_end)},Hook,,0,0,0,,{clean_hook}"
            )

    for seg in segments:
        if not isinstance(seg, dict):
            continue
        seg_start = float(seg.get("start", 0.0))
        seg_end = float(seg.get("end", seg_start))
        text = str(seg.get("text", "")).strip()
        if not text:
            continue
        if seg_end <= cut_start or seg_start >= cut_end:
            continue

        rel_start = max(0.0, seg_start - cut_start)
        rel_end = min(cut_duration, seg_end - cut_start)
        if rel_end - rel_start < 0.15:
            continue

        clean_text = text.replace("\n", " ").replace("{", "").replace("}", "").strip()
        events.append(
            f"Dialogue: 0,{_format_ass_time(rel_start)},{_format_ass_time(rel_end)},Default,,0,0,0,,{clean_text}"
        )

    ass_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")


def _escape_ffmpeg_path(path: Path) -> str:
    """Escapa caracteres especiais de caminho para filtros do FFmpeg."""
    s = str(path.resolve())
    return s.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def render_cuts(
    video_path: str,
    transcript_data: dict[str, Any],
    cuts: list[dict[str, Any]],
    output_dir: Path,
    temp_dir: Path,
) -> list[str]:
    """Renderiza cada trecho em formato vertical 1080x1920 (9:16) com legendas queimadas."""
    output_dir.mkdir(parents=True, exist_ok=True)
    temp_dir.mkdir(parents=True, exist_ok=True)

    source_video = Path(video_path)
    segments = transcript_data.get("segments", [])
    rendered_files: list[str] = []

    with track_step("Edição de Vídeo", f"trechos={len(cuts)}, formato=9:16"):
        for idx, cut in enumerate(cuts, 1):
            if not isinstance(cut, dict):
                continue
            cut_t0 = time.perf_counter()
            raw_start = cut.get("start", cut.get("inicio", 0.0))
            raw_end = cut.get("end", cut.get("fim", 0.0))
            start_sec = max(0.0, float(raw_start))
            end_sec = float(raw_end)
            duration_sec = end_sec - start_sec
            if duration_sec <= 1.0:
                print(f"[Edição] Vídeo {idx} ignorado (duração inválida: {duration_sec:.1f}s).", flush=True)
                continue

            out_file = output_dir / f"{source_video.stem}_corte_{idx:02d}.mp4"
            ass_file = temp_dir / f"{source_video.stem}_corte_{idx:02d}.ass"

            if out_file.exists():
                print(f"[Edição] Vídeo {idx}/{len(cuts)} já existe em {out_file}. Pulando...", flush=True)
                rendered_files.append(str(out_file))
                continue

            hook = str(cut.get("hook") or cut.get("gancho") or "")
            _build_ass_subtitles(segments, start_sec, end_sec, hook, ass_file)
            escaped_ass = _escape_ffmpeg_path(ass_file)

            vf_filter = (
                f"[0:v]scale=1080:1920:force_original_aspect_ratio=increase,"
                f"crop=1080:1920,boxblur=20:5[bg];"
                f"[0:v]scale=1080:-2:force_original_aspect_ratio=decrease[fg];"
                f"[bg][fg]overlay=(W-w)/2:(H-h)/2,subtitles='{escaped_ass}'"
            )

            cmd = [
                "ffmpeg",
                "-y",
                "-ss",
                f"{start_sec:.2f}",
                "-t",
                f"{duration_sec:.2f}",
                "-i",
                str(source_video),
                "-filter_complex",
                vf_filter,
                "-c:v",
                "libx264",
                "-preset",
                "fast",
                "-crf",
                "23",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                "-movflags",
                "+faststart",
                str(out_file),
            ]

            print(
                f"[Edição] Renderizando vídeo {idx}/{len(cuts)} ({start_sec:.1f}s -> {end_sec:.1f}s, "
                f"{duration_sec:.1f}s)... | {get_resource_snapshot()}",
                flush=True,
            )

            try:
                subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            except subprocess.CalledProcessError as exc:
                err_tail = exc.stderr.decode("utf-8", errors="ignore")[-600:]
                print(f"[Edição] Falha no vídeo {idx}: {err_tail}", flush=True)
                continue
            finally:
                if ass_file.exists():
                    ass_file.unlink()

            cut_elapsed = time.perf_counter() - cut_t0
            print(
                f"[Edição] Vídeo {idx}/{len(cuts)} salvo em {out_file.name} "
                f"({format_duration(cut_elapsed)}).",
                flush=True,
            )
            rendered_files.append(str(out_file))

    return rendered_files
