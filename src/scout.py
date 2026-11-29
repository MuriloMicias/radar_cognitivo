import json
import re
import subprocess
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

from src.monitor import format_duration, get_resource_snapshot, track_step


DEFAULT_MIN_DURATION_SEC = 600    # 10 minutos
DEFAULT_MAX_DURATION_SEC = 7200   # 120 minutos (2h)

THEMATIC_AXES: dict[str, list[str]] = {
    "ciencia": [
        "ciencia",
        "pesquisa cientifica",
        "metodo cientifico",
        "descoberta cientifica",
        "science",
    ],
    "tecnologia": [
        "tecnologia",
        "inteligencia artificial",
        "ia",
        "sistemas autonomos",
        "computacao",
        "technology",
        "ai",
    ],
    "neurociencia": [
        "neurociencia",
        "neuroplasticidade",
        "cognicao",
        "cerebro",
        "atencao",
        "memoria",
        "neuroscience",
        "cognition",
    ],
    "adaptacao_humana_ia": [
        "adaptacao humana",
        "humanidade",
        "autonomia humana",
        "trabalho e ia",
        "educacao e ia",
        "etica",
        "sociedade",
        "human adaptation",
    ],
}

DEFAULT_QUERIES = [
    "inteligencia artificial e humanidade podcast",
    "futuro da humanidade inteligencia artificial neurociencia",
    "etica autonomia humana inteligencia artificial entrevista",
    "neurociencia e inteligencia artificial palestra",
    "adaptacao humana inteligencia artificial declaracao",
]

DEFAULT_RSS_FEEDS: list[dict[str, str]] = [
    {
        "name": "Google News - IA e Cognicao",
        "url": "https://news.google.com/rss/search?q=(inteligencia+artificial+OR+neurociencia)+(humanidade+OR+ciencia+OR+tecnologia)&hl=pt-BR&gl=BR&ceid=BR:pt-419",
    },
    {
        "name": "Google News - Entrevistas e Palestras IA/Ciencia",
        "url": "https://news.google.com/rss/search?q=(entrevista+OR+palestra+OR+podcast)+(neurociencia+OR+inteligencia+artificial+OR+ciencia)&hl=pt-BR&gl=BR&ceid=BR:pt-419",
    },
]

FORMAT_HINTS: dict[str, tuple[str, ...]] = {
    "entrevista": ("entrevista", "interview", "conversa com", "bate-papo", "fala ao", "diz que"),
    "podcast": ("podcast", "episodio", "ep.", "cast"),
    "palestra": ("palestra", "keynote", "ted", "talk", "seminario", "conferencia", "aula"),
    "declaracao": ("declaracao", "afirma", "alerta", "defende", "manifesto", "pronunciamento", "anuncia"),
    "noticia": ("noticia", "estudo", "pesquisa", "relatorio", "publica", "artigo"),
}


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def _term_matches(term: str, haystack: str) -> bool:
    norm_term = _normalize_text(term)
    if not norm_term:
        return False
    if len(norm_term) <= 3:
        return re.search(rf"(?<![a-z0-9_]){re.escape(norm_term)}(?![a-z0-9_])", haystack) is not None
    return re.search(rf"\b{re.escape(norm_term)}\b", haystack) is not None


def _infer_format(title: str, summary: str = "", default_format: str = "noticia") -> str:
    haystack = _normalize_text(f"{title} {summary}")
    for fmt, hints in FORMAT_HINTS.items():
        if any(_term_matches(h, haystack) or h in haystack for h in hints):
            return fmt
    return default_format


def _classify_axes_and_keywords(
    title: str,
    summary: str = "",
    extra_keywords: list[str] | None = None,
) -> tuple[list[str], list[str], int]:
    haystack = _normalize_text(f"{title} {summary}")
    matched_axes: list[str] = []
    matched_keywords: list[str] = []

    for axis, terms in THEMATIC_AXES.items():
        axis_hit = False
        for term in terms:
            if _term_matches(term, haystack):
                axis_hit = True
                if term not in matched_keywords:
                    matched_keywords.append(term)
        if axis_hit:
            matched_axes.append(axis)

    for kw in extra_keywords or []:
        if _term_matches(kw, haystack) and kw not in matched_keywords:
            matched_keywords.append(kw)

    score = len(matched_axes) * 10 + len(matched_keywords) * 3
    return matched_axes, matched_keywords, score


def _load_seen(seen_path: Path) -> set[str]:
    if not seen_path.exists():
        return set()
    data = json.loads(seen_path.read_text(encoding="utf-8"))
    return set(data.get("seen_urls", []))


def _save_seen(seen_path: Path, seen_urls: set[str]) -> None:
    seen_path.parent.mkdir(parents=True, exist_ok=True)
    seen_path.write_text(
        json.dumps({"seen_urls": sorted(seen_urls)}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _passes_duration_filter(
    duration_sec: Any,
    min_duration_sec: int | None,
    max_duration_sec: int | None,
    allow_unknown_duration: bool = True,
) -> tuple[bool, bool]:
    """Retorna (aprovado, duracao_desconhecida)."""
    if duration_sec is None:
        return (allow_unknown_duration, True)

    try:
        dur = float(duration_sec)
    except (TypeError, ValueError):
        return (allow_unknown_duration, True)

    if min_duration_sec is not None and dur < min_duration_sec:
        return (False, False)
    if max_duration_sec is not None and dur > max_duration_sec:
        return (False, False)

    return (True, False)


def _fetch_rss_items(feed: dict[str, str], timeout_sec: int = 12) -> list[dict[str, Any]]:
    """Coleta itens de um feed RSS/Atom via requests e ElementTree."""
    resp = requests.get(
        feed["url"],
        timeout=timeout_sec,
        headers={"User-Agent": "RadarCognitivoScout/0.2 (+https://github.com)"},
    )
    resp.raise_for_status()
    root = ET.fromstring(resp.text)

    items: list[dict[str, Any]] = []
    raw_entries = root.findall(".//item") or root.findall(".//{http://www.w3.org/2005/Atom}entry")

    for entry in raw_entries:
        title_el = entry.find("title")
        if title_el is None:
            title_el = entry.find("{http://www.w3.org/2005/Atom}title")

        link_el = entry.find("link")
        url = ""
        if link_el is not None:
            url = (link_el.text or link_el.attrib.get("href") or "").strip()
        if not url:
            atom_link = entry.find("{http://www.w3.org/2005/Atom}link")
            if atom_link is not None:
                url = (atom_link.attrib.get("href") or atom_link.text or "").strip()

        desc_el = entry.find("description")
        if desc_el is None:
            desc_el = entry.find("summary") or entry.find("{http://www.w3.org/2005/Atom}summary")
        summary = re.sub(r"<[^>]+>", " ", desc_el.text or "") if desc_el is not None else ""
        summary = re.sub(r"\s+", " ", summary).strip()

        pub_el = entry.find("pubDate")
        if pub_el is None:
            pub_el = entry.find("{http://www.w3.org/2005/Atom}updated")
        published_at = (pub_el.text or "").strip() if pub_el is not None else ""

        title = re.sub(r"\s+", " ", (title_el.text or "") if title_el is not None else "").strip()
        if not title or not url:
            continue

        items.append(
            {
                "title": title,
                "url": url,
                "source_name": feed.get("name", "RSS"),
                "source_type": "rss",
                "summary": summary,
                "published_at": published_at,
            }
        )

    return items


def build_topic_queries(
    keywords: list[str] | None = None,
    formats: list[str] | None = None,
) -> list[str]:
    """Combina palavras-chave definidas com formatos (podcast, entrevista, palestra, declaracao, noticia)."""
    base_keywords = keywords or [
        "inteligencia artificial e humanidade",
        "neurociencia e inteligencia artificial",
        "adaptacao humana inteligencia artificial",
        "ciencia tecnologia autonomia humana",
    ]
    target_formats = formats or ["podcast", "entrevista", "palestra", "declaracao"]

    queries: list[str] = list(dict.fromkeys(DEFAULT_QUERIES))
    for kw in base_keywords:
        clean_kw = kw.strip()
        if not clean_kw:
            continue
        for fmt in target_formats:
            q = f"{clean_kw} {fmt}".strip()
            if q not in queries:
                queries.append(q)
    return queries


def scan_topics(
    keywords: list[str] | None = None,
    queries: list[str] | None = None,
    rss_feeds: list[dict[str, str]] | None = None,
    formats: list[str] | None = None,
    per_query: int = 4,
    include_youtube: bool = True,
    include_rss: bool = True,
    require_theme_match: bool = True,
    min_duration_sec: int | None = DEFAULT_MIN_DURATION_SEC,
    max_duration_sec: int | None = DEFAULT_MAX_DURATION_SEC,
    allow_unknown_duration: bool = True,
    temp_dir: Path = Path("temp"),
    topics_path: Path = Path("temp/radar_topics.json"),
    seen_path: Path = Path("temp/radar_seen.json"),
) -> list[dict[str, Any]]:
    """
    Busca assuntos (notícias, podcasts, entrevistas, palestras, declarações etc.)
    filtrados pelos eixos temáticos e palavras-chave do Radar Cognitivo.
    """
    active_queries = queries or build_topic_queries(keywords=keywords, formats=formats)
    active_feeds = rss_feeds if rss_feeds is not None else DEFAULT_RSS_FEEDS
    seen_urls = _load_seen(seen_path)
    collected: list[dict[str, Any]] = []

    t0 = time.perf_counter()
    with track_step(
        "Monitoramento de Assuntos",
        f"queries={len(active_queries) if include_youtube else 0}, rss={len(active_feeds) if include_rss else 0}",
    ):
        if include_rss:
            for feed in active_feeds:
                try:
                    rss_items = _fetch_rss_items(feed)
                except Exception as exc:
                    print(f"[Radar/RSS] Aviso em '{feed.get('name', feed.get('url'))}': {exc}", flush=True)
                    continue

                for item in rss_items:
                    url = item["url"]
                    if url in seen_urls:
                        continue
                    axes, kws, score = _classify_axes_and_keywords(
                        item["title"],
                        item.get("summary", ""),
                        extra_keywords=keywords,
                    )
                    if require_theme_match and not axes:
                        continue

                    seen_urls.add(url)
                    collected.append(
                        {
                            "title": item["title"],
                            "url": url,
                            "format": _infer_format(item["title"], item.get("summary", ""), "noticia"),
                            "axes": axes,
                            "matched_keywords": kws,
                            "relevance_score": score,
                            "source_type": "rss",
                            "source_name": item["source_name"],
                            "published_at": item.get("published_at") or None,
                            "duration_sec": None,
                            "duration_human": None,
                            "discovered_at": datetime.now(timezone.utc).isoformat(),
                        }
                    )

        if include_youtube:
            for q in active_queries:
                try:
                    cmd = [
                        "yt-dlp",
                        "--dump-single-json",
                        "--flat-playlist",
                        "--no-warnings",
                        f"ytsearch{per_query}:{q}",
                    ]
                    proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
                    entries = json.loads(proc.stdout).get("entries") or []
                except Exception as exc:
                    print(f"[Radar/YT] Aviso na busca '{q}': {exc}", flush=True)
                    continue

                for item in entries:
                    vid_id = item.get("id")
                    url = item.get("url") or (f"https://www.youtube.com/watch?v={vid_id}" if vid_id else None)
                    if not url or url in seen_urls:
                        continue

                    raw_duration = item.get("duration")
                    passed, unknown_dur = _passes_duration_filter(
                        duration_sec=raw_duration,
                        min_duration_sec=min_duration_sec,
                        max_duration_sec=max_duration_sec,
                        allow_unknown_duration=allow_unknown_duration,
                    )
                    if not passed:
                        continue

                    title = str(item.get("title") or "").strip()
                    channel = str(item.get("uploader") or item.get("channel") or "").strip()
                    axes, kws, score = _classify_axes_and_keywords(
                        f"{title} {q}",
                        channel,
                        extra_keywords=keywords,
                    )
                    if require_theme_match and not axes:
                        continue

                    seen_urls.add(url)
                    duration_int = int(float(raw_duration)) if isinstance(raw_duration, (int, float)) else None
                    collected.append(
                        {
                            "title": title,
                            "url": url,
                            "format": _infer_format(f"{title} {q}", channel, "video"),
                            "axes": axes,
                            "matched_keywords": kws,
                            "relevance_score": score,
                            "source_type": "youtube",
                            "source_name": channel or q,
                            "published_at": None,
                            "duration_sec": duration_int,
                            "duration_human": (
                                format_duration(float(duration_int)) if duration_int is not None else None
                            ),
                            "duration_unknown": unknown_dur,
                            "source_query": q,
                            "discovered_at": datetime.now(timezone.utc).isoformat(),
                        }
                    )

        collected.sort(key=lambda x: x.get("relevance_score", 0), reverse=True)
        _save_seen(seen_path, seen_urls)
        temp_dir.mkdir(parents=True, exist_ok=True)
        topics_path.write_text(
            json.dumps(collected, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    print(
        f"[Radar] {len(collected)} assuntos aprovados nos eixos temáticos "
        f"({format_duration(time.perf_counter() - t0)}) | {get_resource_snapshot()}",
        flush=True,
    )
    return collected


def search_youtube_candidates(
    query: str,
    limit: int = 5,
    min_duration_sec: int | None = 600,
    max_duration_sec: int | None = 7200,
    allow_unknown_duration: bool = True,
) -> list[dict[str, Any]]:
    """Busca metadados de vídeos no YouTube sem baixar mídia e aplica filtro de duração."""
    cmd = [
        "yt-dlp",
        "--dump-single-json",
        "--flat-playlist",
        "--no-warnings",
        f"ytsearch{limit}:{query}",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
    payload = json.loads(proc.stdout)
    entries = payload.get("entries", []) or []

    results: list[dict[str, Any]] = []
    for item in entries:
        vid_id = item.get("id")
        url = item.get("url") or (f"https://www.youtube.com/watch?v={vid_id}" if vid_id else None)
        if not url:
            continue

        raw_duration = item.get("duration")
        passed, unknown_dur = _passes_duration_filter(
            duration_sec=raw_duration,
            min_duration_sec=min_duration_sec,
            max_duration_sec=max_duration_sec,
            allow_unknown_duration=allow_unknown_duration,
        )
        if not passed:
            continue

        duration_int = int(float(raw_duration)) if isinstance(raw_duration, (int, float)) else None

        results.append(
            {
                "title": str(item.get("title") or "").strip(),
                "url": url,
                "channel": str(item.get("uploader") or item.get("channel") or "").strip(),
                "duration_sec": duration_int,
                "duration_human": format_duration(float(duration_int)) if duration_int is not None else None,
                "duration_unknown": unknown_dur,
                "source_query": query,
            }
        )
    return results


def discover_topics(
    queries: list[str] | None = None,
    per_query: int = 5,
    min_duration_sec: int | None = 600,
    max_duration_sec: int | None = 7200,
    allow_unknown_duration: bool = True,
    temp_dir: Path = Path("temp"),
    candidates_path: Path = Path("temp/radar_candidates.json"),
    seen_path: Path = Path("temp/radar_seen.json"),
) -> list[dict[str, Any]]:
    """Coleta novos candidatos filtrados por duração evitando URLs já vistas."""
    active_queries = queries or DEFAULT_QUERIES
    seen_urls = _load_seen(seen_path)
    fresh_candidates: list[dict[str, Any]] = []
    filtered_out = 0

    t0 = time.perf_counter()
    with track_step(
        "Monitoramento YouTube",
        f"queries={len(active_queries)}, dur=[{min_duration_sec}s..{max_duration_sec}s]",
    ):
        for q in active_queries:
            try:
                cmd = [
                    "yt-dlp",
                    "--dump-single-json",
                    "--flat-playlist",
                    "--no-warnings",
                    f"ytsearch{per_query}:{q}",
                ]
                proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
                entries = json.loads(proc.stdout).get("entries") or []
            except Exception as exc:
                print(f"[Radar] Aviso na busca '{q}': {exc}", flush=True)
                continue

            for item in entries:
                vid_id = item.get("id")
                url = item.get("url") or (f"https://www.youtube.com/watch?v={vid_id}" if vid_id else None)
                if not url or url in seen_urls:
                    continue

                raw_duration = item.get("duration")
                passed, unknown_dur = _passes_duration_filter(
                    duration_sec=raw_duration,
                    min_duration_sec=min_duration_sec,
                    max_duration_sec=max_duration_sec,
                    allow_unknown_duration=allow_unknown_duration,
                )
                if not passed:
                    filtered_out += 1
                    continue

                seen_urls.add(url)
                duration_int = int(float(raw_duration)) if isinstance(raw_duration, (int, float)) else None
                fresh_candidates.append(
                    {
                        "title": str(item.get("title") or "").strip(),
                        "url": url,
                        "channel": str(item.get("uploader") or item.get("channel") or "").strip(),
                        "duration_sec": duration_int,
                        "duration_human": (
                            format_duration(float(duration_int)) if duration_int is not None else None
                        ),
                        "duration_unknown": unknown_dur,
                        "source_query": q,
                        "discovered_at": datetime.now(timezone.utc).isoformat(),
                    }
                )

        _save_seen(seen_path, seen_urls)
        temp_dir.mkdir(parents=True, exist_ok=True)
        candidates_path.write_text(
            json.dumps(fresh_candidates, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    print(
        f"[Radar] {len(fresh_candidates)} aprovados | {filtered_out} fora da duração "
        f"({format_duration(time.perf_counter() - t0)}) | {get_resource_snapshot()}",
        flush=True,
    )
    return fresh_candidates