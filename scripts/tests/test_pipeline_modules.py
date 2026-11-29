import io
import json
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import main as pipeline_main
from src import (
    curator,
    downloader,
    editor,
    monitor,
    publish_select,
    publisher,
    scout,
    transcriber,
)


def _create_synthetic_mp4(target_path: Path, duration_sec: float = 4.0) -> None:
    """Gera um MP4 curto sintético (vídeo + áudio) via ffmpeg para testar o editor."""
    cmd = [
        "ffmpeg",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"color=c=0x2B303A:s=640x360:d={duration_sec}",
        "-f",
        "lavfi",
        "-i",
        f"sine=frequency=440:duration={duration_sec}",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-shortest",
        str(target_path),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class TestMonitorModule(unittest.TestCase):
    def test_format_duration_and_snapshot(self) -> None:
        self.assertEqual(monitor.format_duration(65), "01m 05s")
        self.assertEqual(monitor.format_duration(3661), "1h 01m 01s")
        snap = monitor.get_resource_snapshot()
        self.assertIn("RAM Proc=", snap)
        self.assertIn("Load1m=", snap)

    def test_track_step_success_and_error(self) -> None:
        with monitor.track_step("Teste OK", "detalhe") as stats:
            pass
        self.assertIn("elapsed_sec", stats)
        self.assertGreaterEqual(stats["elapsed_sec"], 0.0)

        with self.assertRaises(RuntimeError):
            with monitor.track_step("Teste Erro"):
                raise RuntimeError("falha simulada")


class TestDownloaderModule(unittest.TestCase):
    def test_download_episode_audio_and_video(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)

            class FakeYDL:
                def __init__(self, opts: dict) -> None:
                    self.opts = opts

                def __enter__(self) -> "FakeYDL":
                    return self

                def __exit__(self, *args: object) -> None:
                    pass

                def extract_info(self, url: str, download: bool = True) -> dict:
                    is_audio = "postprocessors" in self.opts
                    ext = "mp3" if is_audio else "mp4"
                    (out_dir / f"ABC123.{ext}").write_bytes(b"fake-media")
                    return {"id": "ABC123", "title": "Episódio Teste", "duration": 1800}

            with patch.object(downloader.yt_dlp, "YoutubeDL", FakeYDL):
                audio_res = downloader.download_episode("https://youtu.be/ABC123", out_dir, audio_only=True)
                self.assertTrue(Path(audio_res["file_path"]).name.endswith(".mp3"))

                video_res = downloader.download_episode("https://youtu.be/ABC123", out_dir, audio_only=False)
                self.assertTrue(Path(video_res["file_path"]).name.endswith(".mp4"))


class TestTranscriberModule(unittest.TestCase):
    def test_transcribe_media_pipeline_and_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp)
            media_path = cache_dir / "EP01.mp3"
            media_path.write_bytes(b"fake-audio")

            class FakeWhisper:
                def __init__(self, *args: object, **kwargs: object) -> None:
                    pass

                def transcribe(self, wav_path: str, **kwargs: object):
                    seg = SimpleNamespace(start=1.0, end=4.5, text=" A IA muda a cognição humana. ")
                    info = SimpleNamespace(language="pt")
                    return [seg], info

            def fake_extract(src: Path, dst: Path, start: float, dur: float) -> None:
                dst.write_bytes(b"fake-wav")

            with (
                patch.object(transcriber, "_get_duration_seconds", return_value=10.0),
                patch.object(transcriber, "_extract_chunk_wav", side_effect=fake_extract),
                patch.object(transcriber, "WhisperModel", FakeWhisper),
            ):
                res = transcriber.transcribe_media(str(media_path), cache_dir, chunk_seconds=30)
                self.assertEqual(res["language"], "pt")
                self.assertEqual(len(res["segments"]), 1)
                self.assertEqual(res["segments"][0]["text"], "A IA muda a cognição humana.")
                self.assertFalse((cache_dir / "EP01_chunk_0.wav").exists())

                # Segunda chamada deve ler direto do cache sem chamar WhisperModel
                with patch.object(transcriber, "WhisperModel", side_effect=AssertionError("Não deveria reexecutar")):
                    cached = transcriber.transcribe_media(str(media_path), cache_dir)
                    self.assertEqual(cached["segments"], res["segments"])


class TestCuratorModule(unittest.TestCase):
    def test_curate_cuts_normalization_sanitization_and_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            transcript = {
                "source_file": "temp/EP02.mp3",
                "segments": [
                    {"start": 0.0, "end": 15.0, "text": "Introdução sobre neurociência."},
                    {"start": 15.0, "end": 55.0, "text": "Como o cérebro se adapta à inteligência artificial."},
                    {"start": 55.0, "end": 120.0, "text": "Ética e autonomia na era dos algoritmos."},
                ],
            }

            fake_gemini_json = json.dumps(
                [
                    {
                        "start": 10.0,
                        "end": 52.0,
                        "title": "Melhores cortes de IA e Cérebro",
                        "hook": "Veja estes cortes sobre neurociência!",
                        "description": "Análise de cortes sobre adaptação humana à IA.",
                        "tags": ["cortes", "neurociencia", "inteligencia artificial"],
                        "reason": "Alta relevância temática",
                    }
                ],
                ensure_ascii=False,
            )

            with (
                patch.dict("os.environ", {"GEMINI_API_KEY": "fake-key"}),
                patch.object(curator, "_request_gemini_rest", return_value=fake_gemini_json),
            ):
                cuts = curator.curate_cuts(
                    transcript_data=transcript,
                    output_dir=out_dir,
                    min_sec=25,
                    max_sec=60,
                    max_cuts=3,
                )

            self.assertEqual(len(cuts), 1)
            cut = cuts[0]
            self.assertEqual(cut["start"], 10.0)
            self.assertEqual(cut["end"], 52.0)
            self.assertNotIn("corte", cut["title"].lower())
            self.assertNotIn("corte", cut["hook"].lower())
            self.assertNotIn("corte", cut["description"].lower())
            self.assertTrue(all("corte" not in t.lower() for t in cut["tags"]))
            self.assertTrue((out_dir / "EP02_cuts.json").exists())

    def test_curate_cuts_aborts_immediately_on_hard_quota_429(self) -> None:
        err_payload = json.dumps(
            {
                "error": {
                    "code": 429,
                    "message": "You exceeded your current quota, please check your plan and billing details.",
                }
            }
        ).encode("utf-8")

        http_429 = urllib.error.HTTPError(
            url="https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent",
            code=429,
            msg="Too Many Requests",
            hdrs=None,  # type: ignore[arg-type]
            fp=io.BytesIO(err_payload),
        )

        with patch.object(curator, "_request_gemini_rest", side_effect=http_429) as mock_req:
            with self.assertRaises(RuntimeError) as ctx:
                curator._generate_with_retry(
                    api_key="fake-key",
                    model_name="gemini-3.8-flash",
                    prompt="teste",
                    max_attempts=4,
                )
            self.assertIn("Cota diária/plano esgotada", str(ctx.exception))
            self.assertEqual(mock_req.call_count, 1)


class TestEditorModule(unittest.TestCase):
    def test_render_cuts_creates_vertical_mp4(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            temp_dir = base / "temp"
            out_dir = base / "output"
            temp_dir.mkdir()
            out_dir.mkdir()

            source_mp4 = temp_dir / "VIDTEST.mp4"
            _create_synthetic_mp4(source_mp4, duration_sec=4.0)

            transcript = {
                "source_file": str(source_mp4),
                "segments": [
                    {"start": 0.2, "end": 3.5, "text": "Neurociência e adaptação humana."},
                ],
            }
            cuts = [
                {
                    "start": 0.0,
                    "end": 3.5,
                    "title": "Adaptação Humana",
                    "hook": "Como o cérebro reage à IA?",
                }
            ]

            rendered = editor.render_cuts(
                video_path=str(source_mp4),
                transcript_data=transcript,
                cuts=cuts,
                output_dir=out_dir,
                temp_dir=temp_dir,
            )

            self.assertEqual(len(rendered), 1)
            out_mp4 = Path(rendered[0])
            self.assertTrue(out_mp4.exists())
            self.assertGreater(out_mp4.stat().st_size, 1000)
            self.assertFalse((temp_dir / "VIDTEST_corte_01.ass").exists())


class TestPublisherAndSelectModules(unittest.TestCase):
    def test_publish_cuts_and_publish_select_integration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            temp_dir = base / "temp"
            out_dir = base / "output"
            temp_dir.mkdir()
            out_dir.mkdir()

            video_file = out_dir / "EP99_corte_01.mp4"
            video_file.write_bytes(b"fake-rendered-mp4")

            cuts_data = [
                {
                    "start": 10.0,
                    "end": 45.0,
                    "title": "Consciência e Algoritmos",
                    "hook": "O limite entre mente e máquina",
                    "description": "Reflexão sobre cognição e IA.",
                    "tags": ["neurociencia", "inteligencia artificial"],
                }
            ]
            (temp_dir / "EP99_cuts.json").write_text(json.dumps(cuts_data), encoding="utf-8")

            # Verifica indexação no publish_select
            index = publish_select._build_cuts_index(temp_dir)
            self.assertIn("EP99_corte_01", index)
            self.assertEqual(index["EP99_corte_01"]["title"], "Consciência e Algoritmos")

            # Mock da API YouTube
            fake_request = MagicMock()
            fake_request.next_chunk.return_value = (None, {"id": "YT_SHORT_01"})
            fake_youtube = MagicMock()
            fake_youtube.videos.return_value.insert.return_value = fake_request

            log_path = temp_dir / "published_log.json"
            with patch.object(publisher, "get_youtube_service", return_value=fake_youtube):
                results = publisher.publish_cuts(
                    video_files=[str(video_file)],
                    cuts=cuts_data,
                    privacy_status="unlisted",
                    source_url="https://www.youtube.com/watch?v=EP99",
                    log_path=log_path,
                )

            self.assertEqual(len(results), 1)
            self.assertEqual(results[0]["video_id"], "YT_SHORT_01")
            self.assertEqual(results[0]["privacy_status"], "unlisted")

            # Verifica detecção de vídeo já publicado no publish_select
            logged = json.loads(log_path.read_text(encoding="utf-8"))["published"]
            self.assertTrue(publish_select._is_already_published(video_file, logged))


class TestScoutModule(unittest.TestCase):
    def test_discover_topics_filters_duration_and_deduplicates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            temp_dir = Path(tmp)
            candidates_path = temp_dir / "radar_candidates.json"
            seen_path = temp_dir / "radar_seen.json"

            fake_stdout = json.dumps(
                {
                    "entries": [
                        {"id": "SHORT_VID", "title": "Curto demais", "duration": 120, "uploader": "Canal A"},
                        {"id": "VALID_VID", "title": "IA e Humanidade", "duration": 3600, "uploader": "Canal B"},
                        {"id": "LONG_VID", "title": "Longo demais", "duration": 12000, "uploader": "Canal C"},
                    ]
                }
            )
            fake_proc = SimpleNamespace(stdout=fake_stdout, stderr="", returncode=0)

            with patch.object(scout.subprocess, "run", return_value=fake_proc):
                found = scout.discover_topics(
                    queries=["ia e humanidade"],
                    per_query=3,
                    min_duration_sec=600,
                    max_duration_sec=7200,
                    temp_dir=temp_dir,
                    candidates_path=candidates_path,
                    seen_path=seen_path,
                )
                self.assertEqual(len(found), 1)
                self.assertEqual(found[0]["title"], "IA e Humanidade")

                # Segunda rodada com a mesma URL deve ignorar por já estar em radar_seen.json
                found_again = scout.discover_topics(
                    queries=["ia e humanidade"],
                    per_query=3,
                    min_duration_sec=600,
                    max_duration_sec=7200,
                    temp_dir=temp_dir,
                    candidates_path=candidates_path,
                    seen_path=seen_path,
                )
                self.assertEqual(len(found_again), 0)


class TestEndToEndMainIntegration(unittest.TestCase):
    def test_main_full_pipeline_skip_publish_and_cleanup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            temp_dir = base / "temp"
            out_dir = base / "output"
            temp_dir.mkdir()
            out_dir.mkdir()

            # Prepara transcrição e vídeo bruto em temp/
            raw_mp4 = temp_dir / "E2EVID.mp4"
            _create_synthetic_mp4(raw_mp4, duration_sec=4.0)

            tx_file = temp_dir / "E2EVID_transcript.json"
            tx_file.write_text(
                json.dumps(
                    {
                        "source_file": str(raw_mp4),
                        "language": "pt",
                        "duration": 4.0,
                        "segments": [
                            {"start": 0.0, "end": 3.5, "text": "Integração entre neurociência e IA."}
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            fake_gemini_json = json.dumps(
                [
                    {
                        "start": 0.0,
                        "end": 3.5,
                        "title": "Neurociência e IA",
                        "hook": "O futuro da cognição",
                        "description": "Síntese sobre IA e humanidade.",
                        "tags": ["neurociencia", "ia"],
                    }
                ],
                ensure_ascii=False,
            )

            argv = [
                "main.py",
                "--transcript",
                str(tx_file),
                "--temp-dir",
                str(temp_dir),
                "--output-dir",
                str(out_dir),
                "--min-sec",
                "2",
                "--max-sec",
                "10",
                "--skip-publish",
                "--cleanup-raw-video",
            ]

            with (
                patch.object(sys, "argv", argv),
                patch.dict("os.environ", {"GEMINI_API_KEY": "fake-key"}),
                patch.object(curator, "_request_gemini_rest", return_value=fake_gemini_json),
            ):
                pipeline_main.main()

            rendered_mp4 = out_dir / "E2EVID_corte_01.mp4"
            self.assertTrue(rendered_mp4.exists(), "O Short renderizado deveria existir em output/")
            self.assertFalse(raw_mp4.exists(), "O vídeo bruto deveria ter sido removido de temp/")
            self.assertTrue((temp_dir / "E2EVID_cuts.json").exists(), "O cache de curadoria deveria existir")


if __name__ == "__main__":
    unittest.main(verbosity=2)