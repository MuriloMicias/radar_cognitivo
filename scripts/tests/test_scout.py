import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.scout import (
    _classify_axes_and_keywords,
    _infer_format,
    build_topic_queries,
    scan_topics,
)

SAMPLE_RSS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>Feed Teste</title>
    <item>
      <title>Neurocientista alerta sobre adaptacao humana a inteligencia artificial em entrevista</title>
      <link>https://example.com/artigo-neuro-ia</link>
      <description>Debate sobre cognicao, neuroplasticidade e autonomia humana.</description>
      <pubDate>Sun, 29 Nov 2026 12:00:00 GMT</pubDate>
    </item>
    <item>
      <title>Receita de bolo de chocolate caseiro</title>
      <link>https://example.com/bolo</link>
      <description>Passo a passo simples para assar no forno.</description>
    </item>
  </channel>
</rss>
"""


class TestScoutTopics(unittest.TestCase):
    def test_classify_axes_and_keywords(self) -> None:
        axes, kws, score = _classify_axes_and_keywords(
            "Estudo de neurociencia investiga adaptacao humana a inteligencia artificial",
            "Pesquisa cientifica e tecnologia cognitiva",
        )
        self.assertIn("ciencia", axes)
        self.assertIn("tecnologia", axes)
        self.assertIn("neurociencia", axes)
        self.assertIn("adaptacao_humana_ia", axes)
        self.assertGreater(score, 0)
        self.assertTrue(len(kws) >= 4)

    def test_infer_format_varied_sources(self) -> None:
        self.assertEqual(_infer_format("Entrevista com pesquisador de IA"), "entrevista")
        self.assertEqual(_infer_format("Novo episodio do podcast sobre cerebro"), "podcast")
        self.assertEqual(_infer_format("Palestra sobre futuro da ciencia"), "palestra")
        self.assertEqual(_infer_format("Lider cientifico faz declaracao sobre autonomia"), "declaracao")

    def test_build_topic_queries_includes_formats(self) -> None:
        queries = build_topic_queries(
            keywords=["neurociencia e ia"],
            formats=["entrevista", "palestra"],
        )
        self.assertIn("neurociencia e ia entrevista", queries)
        self.assertIn("neurociencia e ia palestra", queries)

    @patch("src.scout.subprocess.run")
    @patch("src.scout.requests.get")
    def test_scan_topics_filters_deduplicates_and_saves_json(
        self,
        mock_get: MagicMock,
        mock_run: MagicMock,
    ) -> None:
        mock_resp = MagicMock()
        mock_resp.text = SAMPLE_RSS_XML
        mock_resp.raise_for_status.return_value = None
        mock_get.return_value = mock_resp

        yt_payload = {
            "entries": [
                {
                    "id": "vid123",
                    "url": "https://www.youtube.com/watch?v=vid123",
                    "title": "Palestra: Neurociencia, ciencia e adaptacao humana a IA",
                    "channel": "Canal Ciencia",
                    "duration": 1800,
                }
            ]
        }
        mock_proc = MagicMock()
        mock_proc.stdout = json.dumps(yt_payload)
        mock_run.return_value = mock_proc

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            topics_file = tmp_path / "radar_topics.json"
            seen_file = tmp_path / "radar_seen.json"

            items = scan_topics(
                keywords=["neurociencia", "adaptacao humana"],
                queries=["neurociencia e ia palestra"],
                rss_feeds=[{"name": "RSS Teste", "url": "https://example.com/rss.xml"}],
                per_query=2,
                temp_dir=tmp_path,
                topics_path=topics_file,
                seen_path=seen_file,
            )

            urls = [i["url"] for i in items]
            self.assertIn("https://example.com/artigo-neuro-ia", urls)
            self.assertIn("https://www.youtube.com/watch?v=vid123", urls)
            self.assertNotIn("https://example.com/bolo", urls)
            self.assertTrue(topics_file.exists())

            items_second = scan_topics(
                keywords=["neurociencia", "adaptacao humana"],
                queries=["neurociencia e ia palestra"],
                rss_feeds=[{"name": "RSS Teste", "url": "https://example.com/rss.xml"}],
                per_query=2,
                temp_dir=tmp_path,
                topics_path=topics_file,
                seen_path=seen_file,
            )
            self.assertEqual(items_second, [])


if __name__ == "__main__":
    unittest.main()