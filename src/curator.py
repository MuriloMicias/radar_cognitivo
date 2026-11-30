import json
import os
import re
import socket
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from src.monitor import track_step

DEFAULT_TOPIC_FOCUS = (
    "ciência, tecnologia, neurociência e adaptação humana à inteligência artificial"
)

FORBIDDEN_WORDS = ("genial", "insano", "épico", "epico", "revolucionário", "revolucionario")


def _load_env_file() -> None:
    env_path = Path(__file__).resolve().parents[1] / ".env"
    if not env_path.exists():
        return
    try:
        from dotenv import load_dotenv

        load_dotenv(env_path, override=False)
        return
    except ImportError:
        pass

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


def _get_api_key() -> str:
    _load_env_file()
    key = (
        os.getenv("GEMINI_API_KEY")
        or os.getenv("GOOGLE_API_KEY")
        or ""
    ).strip()
    if not key:
        raise RuntimeError(
            "Chave da API Gemini não encontrada em GEMINI_API_KEY ou GOOGLE_API_KEY."
        )
    return key


def _strip_forbidden_word(text: str) -> str:
    cleaned = text or ""
    for word in FORBIDDEN_WORDS:
        cleaned = re.sub(rf"\b{re.escape(word)}\b", "", cleaned, flags=re.IGNORECASE)
    return re.sub(r"\s{2,}", " ", cleaned).strip()


def _format_transcript_for_prompt(segments: list[dict[str, Any]], max_chars: int = 18000) -> str:
    lines: list[str] = []
    total = 0
    for seg in segments:
        if not isinstance(seg, dict):
            continue
        start = float(seg.get("start", 0.0) or 0.0)
        end = float(seg.get("end", start) or start)
        text = _strip_forbidden_word(str(seg.get("text", "") or ""))
        if not text:
            continue
        line = f"[{start:.1f}s - {end:.1f}s] {text}"
        if total + len(line) + 1 > max_chars:
            break
        lines.append(line)
        total += len(line) + 1
    return "\n".join(lines)


def _extract_json_payload(raw_text: str) -> Any:
    text = (raw_text or "").strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)\s*```", text, flags=re.DOTALL | re.IGNORECASE)
    if fenced:
        text = fenced.group(1).strip()
    return json.loads(text)


def _is_hard_quota_429(body_snippet: str) -> bool:
    lowered = (body_snippet or "").lower()
    return any(
        token in lowered
        for token in (
            "quota",
            "resource_exhausted",
            "per_day",
            "daily",
            "billing",
            "generate_content_free_tier_requests",
            "free_tier_requests",
        )
    )


def _request_gemini_rest(
    api_key: str,
    model_name: str,
    prompt: str,
    timeout_sec: int = 90,
    temperature: float = 0.35,
) -> str:
    clean_model = model_name.removeprefix("models/").strip()
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/{clean_model}:generateContent"
        f"?key={api_key}"
    )
    payload = {
        "contents": [
            {
                "role": "user",
                "parts": [{"text": prompt}],
            }
        ],
        "generationConfig": {
            "temperature": temperature,
            "responseMimeType": "application/json",
        },
    }
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url=url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
        raw_bytes = resp.read()
    parsed = json.loads(raw_bytes.decode("utf-8", errors="replace"))
    candidates = parsed.get("candidates") or []
    if not candidates:
        raise RuntimeError(f"Resposta da API Gemini sem candidatos em {clean_model}: {parsed}")
    parts = ((candidates[0].get("content") or {}).get("parts")) or []
    texts = [str(p.get("text", "")) for p in parts if isinstance(p, dict) and p.get("text")]
    combined = "\n".join(texts).strip()
    if not combined:
        raise RuntimeError(f"Resposta da API Gemini vazia em {clean_model}.")
    return combined


def _generate_with_retry(
    api_key: str,
    model_name: str,
    prompt: str,
    timeout_sec: int = 90,
    max_attempts: int = 2,
    base_delay_sec: float = 2.0,
) -> str:
    last_exc: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            t0 = time.perf_counter()
            text = _request_gemini_rest(
                api_key=api_key,
                model_name=model_name,
                prompt=prompt,
                timeout_sec=timeout_sec,
            )
            elapsed = time.perf_counter() - t0
            print(
                f"[Curadoria] Resposta recebida em {elapsed:.1f}s com {model_name} "
                f"(tentativa {attempt}/{max_attempts}).",
                flush=True,
            )
            return text
        except urllib.error.HTTPError as exc:
            code = getattr(exc, "code", None)
            body_snippet = ""
            try:
                raw_body = exc.read().decode("utf-8", errors="replace").strip()
                body_snippet = raw_body[:600]
            except Exception:
                pass

            if code == 429:
                hard_flag = " (cota/plano)" if _is_hard_quota_429(body_snippet) else ""
                raise RuntimeError(
                    f"Cota/limite atingido (HTTP 429){hard_flag} em {model_name}. "
                    f"Interrompendo retries para preservar a cota restante.\n"
                    f"Detalhe: {body_snippet or exc.reason}"
                ) from exc

            retryable = code in {408, 500, 502, 503, 504}
            if not retryable or attempt == max_attempts:
                raise RuntimeError(
                    f"HTTP {code} na API Gemini ({model_name}): {body_snippet or exc.reason}"
                ) from exc

            wait_s = min(base_delay_sec * attempt, 6.0)
            print(
                f"[Curadoria] Instabilidade HTTP {code} em {model_name} (tentativa {attempt}/{max_attempts}). "
                f"Aguardando {wait_s:.1f}s...",
                flush=True,
            )
            time.sleep(wait_s)
        except Exception as exc:
            last_exc = exc
            msg = str(exc).lower()
            retryable = isinstance(exc, (urllib.error.URLError, TimeoutError, socket.timeout)) or any(
                tok in msg
                for tok in ("timeout", "timed out", "connection", "handshake", "ssl", "reset", "eof")
            )
            if not retryable or attempt == max_attempts:
                raise
            wait_s = min(base_delay_sec * attempt, 6.0)
            print(
                f"[Curadoria] Falha de rede/timeout em {model_name} (tentativa {attempt}/{max_attempts}): {exc}. "
                f"Aguardando {wait_s:.1f}s...",
                flush=True,
            )
            time.sleep(wait_s)

    raise RuntimeError(f"Falha inesperada em {model_name}: {last_exc}")


def _normalize_cuts(
    payload: Any,
    min_sec: int,
    max_sec: int,
    max_cuts: int,
    media_duration: float | None = None,
) -> list[dict[str, Any]]:
    items = payload.get("cuts") if isinstance(payload, dict) else payload
    if not isinstance(items, list):
        raise ValueError("Formato inesperado de cortes retornado pela curadoria.")

    normalized: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        try:
            start = float(item.get("start", 0.0))
            end = float(item.get("end", 0.0))
        except (TypeError, ValueError):
            continue

        if media_duration is not None and media_duration > 0:
            start = max(0.0, min(start, media_duration))
            end = max(start, min(end, media_duration))

        duration = end - start
        if duration <= 0:
            continue
        if duration < min_sec:
            target_end = start + min_sec
            if media_duration is None or target_end <= media_duration:
                end = target_end
        elif duration > max_sec:
            end = start + max_sec

        title = _strip_forbidden_word(str(item.get("title") or "Corte Radar Cognitivo"))[:100]
        description = _strip_forbidden_word(str(item.get("description") or ""))
        hook = _strip_forbidden_word(str(item.get("hook") or ""))

        tags: list[str] = []
        raw_tags = item.get("tags")
        if isinstance(raw_tags, list):
            for t in raw_tags:
                clean_t = _strip_forbidden_word(str(t))
                if clean_t and clean_t.lower() not in {x.lower() for x in tags}:
                    tags.append(clean_t)
        for fallback_tag in [
            "inteligencia artificial",
            "humanidade",
            "neurociencia",
            "tecnologia",
            "radar cognitivo",
        ]:
            if fallback_tag.lower() not in {x.lower() for x in tags}:
                tags.append(fallback_tag)

        normalized.append(
            {
                "start": round(start, 2),
                "end": round(end, 2),
                "title": title,
                "hook": hook,
                "description": description,
                "tags": tags[:15],
            }
        )
        if len(normalized) >= max_cuts:
            break

    if not normalized:
        raise ValueError("Nenhum corte válido foi produzido após normalização.")
    return normalized


def curate_cuts(
    transcript_data: dict[str, Any],
    output_dir: Path,
    min_sec: int = 25,
    max_sec: int = 60,
    max_cuts: int = 5,
    model_name: str = "gemini-3.1-flash-lite",
    topic_focus: str = DEFAULT_TOPIC_FOCUS,
    overwrite: bool = False,
    timeout_sec: int = 90,
) -> list[dict[str, Any]]:
    """Seleciona trechos de alto valor temático para Shorts a partir da transcrição."""
    output_dir.mkdir(parents=True, exist_ok=True)
    source_file = str(transcript_data.get("source_file") or "episodio")
    stem = Path(source_file).stem
    cache_path = output_dir / f"{stem}_cuts.json"

    if cache_path.exists() and not overwrite:
        cached = json.loads(cache_path.read_text(encoding="utf-8"))
        if isinstance(cached, list) and cached:
            print(f"[Curadoria] Usando cache existente: {cache_path} ({len(cached)} trechos)", flush=True)
            return cached

    segments = transcript_data.get("segments") or []
    media_duration_raw = transcript_data.get("duration")
    media_duration = float(media_duration_raw) if media_duration_raw is not None else max(
        (float(s.get("end", 0.0)) for s in segments if isinstance(s, dict)),
        default=None,
    )

    with track_step("Curadoria", f"modelo={model_name}, segmentos={len(segments)}"):
        formatted_text = _format_transcript_for_prompt(segments, max_chars=18000)
        print(f"[Curadoria] Tamanho do texto enviado: {len(formatted_text):,} caracteres.", flush=True)

        prompt = f"""Você é o curador editorial do canal **Radar Cognitivo** (@radarcognitivo.evolution_lab).
Analise a transcrição timestampada abaixo e selecione até {max_cuts} trechos autossuficientes para vídeos curtos (formato vertical 9:16).
Foco temático: {topic_focus}.
Cada trecho deve ter entre {min_sec}s e {max_sec}s e começar e terminar em ideias completas.
Responda estritamente em JSON válido no formato:
{{
  "cuts": [
    {{
      "start": 0.0,
      "end": 45.0,
      "title": "Título direto e analítico",
      "hook": "Frase de abertura do trecho",
      "description": "Resumo objetivo do trecho para o canal Radar Cognitivo",
      "tags": ["neurociencia", "inteligencia artificial", "tecnologia", "humanidade", "radar cognitivo"]
    }}
  ]
}}

Transcrição:
{formatted_text}
"""

        api_key = _get_api_key()
        print(
            f"[Curadoria] Enviando requisição para API Gemini via REST (modelo={model_name})...",
            flush=True,
        )
        raw_output = _generate_with_retry(
            api_key=api_key,
            model_name=model_name,
            prompt=prompt,
            timeout_sec=timeout_sec,
            max_attempts=2,
            base_delay_sec=2.0,
        )

        payload = _extract_json_payload(raw_output)
        cuts = _normalize_cuts(
            payload=payload,
            min_sec=min_sec,
            max_sec=max_sec,
            max_cuts=max_cuts,
            media_duration=media_duration,
        )
        cache_path.write_text(
            json.dumps(cuts, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(
            f"[Curadoria] Concluída ({len(cuts)} corte(s)) e salva em {cache_path}.",
            flush=True,
        )
        return cuts