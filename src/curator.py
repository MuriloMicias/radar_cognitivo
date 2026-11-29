import json
import os
import re
import socket
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from src.monitor import format_duration, get_resource_snapshot, track_step

DEFAULT_TOPIC_FOCUS = (
    "interação entre inteligência artificial e a humanidade "
    "(neurociência, impacto humano, consciência, ética, autonomia, cultura e adaptação humana)"
)

_ORIG_GETADDRINFO = socket.getaddrinfo
_IPV4_PATCHED = False


def _enable_ipv4_first() -> None:
    """Prioriza endereços IPv4 no WSL para evitar atrasos em rotas IPv6."""
    global _IPV4_PATCHED
    if _IPV4_PATCHED:
        return

    def _ipv4_first_getaddrinfo(*args: Any, **kwargs: Any) -> Any:
        results = _ORIG_GETADDRINFO(*args, **kwargs)
        ipv4 = [r for r in results if r and r[0] == socket.AF_INET]
        return ipv4 if ipv4 else results

    socket.getaddrinfo = _ipv4_first_getaddrinfo  # type: ignore[assignment]
    _IPV4_PATCHED = True


def _load_env_file(env_path: Path) -> None:
    """Carrega variáveis KEY=VALUE de um arquivo .env sem sobrescrever variáveis já setadas."""
    if not env_path.exists() or not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and ((val[0] == '"' and val[-1] == '"') or (val[0] == "'" and val[-1] == "'")):
            val = val[1:-1]
        if key and key not in os.environ:
            os.environ[key] = val


def _ensure_env_loaded() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    candidate_paths = [
        repo_root / ".env",
        Path.cwd() / ".env",
    ]
    loaded = False
    for path in candidate_paths:
        if path.exists():
            try:
                from dotenv import load_dotenv  # type: ignore[import-not-found]

                load_dotenv(dotenv_path=path, override=False)
            except ImportError:
                _load_env_file(path)
            loaded = True
    if not loaded:
        try:
            from dotenv import load_dotenv  # type: ignore[import-not-found]

            load_dotenv(override=False)
        except ImportError:
            pass


def _get_api_key() -> str:
    _enable_ipv4_first()
    _ensure_env_loaded()
    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not api_key:
        raise ValueError(
            "Chave da API Gemini não encontrada. Defina GEMINI_API_KEY ou GOOGLE_API_KEY no arquivo .env "
            "ou nas variáveis de ambiente."
        )
    return api_key.strip()


def _extract_text_from_rest_response(data: dict[str, Any]) -> str:
    candidates = data.get("candidates") or []
    if not candidates or not isinstance(candidates, list):
        raise ValueError(f"Resposta da API Gemini sem candidatos: {json.dumps(data)[:400]}")
    content = candidates[0].get("content") or {}
    parts = content.get("parts") or []
    texts: list[str] = []
    for part in parts:
        if isinstance(part, dict) and isinstance(part.get("text"), str):
            texts.append(part["text"])
    result = "\n".join(texts).strip()
    if not result:
        raise ValueError("Resposta da API Gemini veio vazia nas partes de conteúdo.")
    return result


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
    raw_body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url=url,
        data=raw_body,
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
        resp_bytes = resp.read()
    parsed = json.loads(resp_bytes.decode("utf-8"))
    if not isinstance(parsed, dict):
        raise ValueError("Payload JSON da API Gemini inesperado.")
    return _extract_text_from_rest_response(parsed)


def _is_hard_quota_429(body_snippet: str) -> bool:
    """Identifica se o HTTP 429 corresponde a cota esgotada (ex.: limite diário RPD), sem sentido repetir."""
    lower = body_snippet.lower()
    return any(
        marker in lower
        for marker in (
            "exceeded your current quota",
            "perday",
            "per_day",
            "daily",
            "billing details",
            "free_tier_requests",
        )
    )


def _generate_with_retry(
    api_key: str,
    model_name: str,
    prompt: str,
    timeout_sec: int = 90,
    max_attempts: int = 4,
    base_delay_sec: float = 4.0,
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
            last_exc = exc
            code = exc.code
            body_snippet = ""
            try:
                body_snippet = exc.read().decode("utf-8", errors="replace")[:400]
            except Exception:
                pass

            if code == 429 and _is_hard_quota_429(body_snippet):
                raise RuntimeError(
                    f"Cota diária/plano esgotada (HTTP 429) em {model_name}. "
                    f"Aguarde a renovação da cota ou ajuste o plano antes de rodar novamente.\n"
                    f"Detalhe: {body_snippet or exc.reason}"
                ) from exc

            retryable = code in {408, 429, 500, 502, 503, 504}
            if not retryable or attempt == max_attempts:
                raise RuntimeError(
                    f"HTTP {code} na API Gemini ({model_name}): {body_snippet or exc.reason}"
                ) from exc
            wait_s = min(base_delay_sec * (2 ** (attempt - 1)), 25.0)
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
            wait_s = min(base_delay_sec * (2 ** (attempt - 1)), 25.0)
            print(
                f"[Curadoria] Falha de rede/timeout em {model_name} (tentativa {attempt}/{max_attempts}): {exc}. "
                f"Aguardando {wait_s:.1f}s...",
                flush=True,
            )
            time.sleep(wait_s)

    if last_exc:
        raise last_exc
    raise RuntimeError("Falha inesperada na requisição ao Gemini.")


def _format_transcript_for_prompt(segments: list[dict[str, Any]], max_chars: int = 25000) -> str:
    lines: list[str] = []
    total_chars = 0
    for seg in segments:
        start = float(seg.get("start", 0.0))
        end = float(seg.get("end", start))
        text = str(seg.get("text", "")).strip()
        if not text:
            continue
        line = f"[{start:.1f}s - {end:.1f}s] {text}"
        if total_chars + len(line) + 1 > max_chars:
            break
        lines.append(line)
        total_chars += len(line) + 1
    return "\n".join(lines)


def _strip_forbidden_word(text: str) -> str:
    """Remove ocorrências indesejadas da palavra 'cortes' em metadados públicos."""
    cleaned = re.sub(r"\bcortes?\b", "", text, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    cleaned = re.sub(r"\s+([.,!?;:])", r"\1", cleaned)
    return cleaned.strip(" -|/")


def _extract_json_array(raw_text: str) -> list[dict[str, Any]]:
    text = raw_text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\[[\s\S]*\]", text)
        if not match:
            raise ValueError(f"Resposta do Gemini não contém um JSON válido: {raw_text[:400]}")
        parsed = json.loads(match.group(0))

    if isinstance(parsed, dict):
        for key in ("cuts", "segments", "items", "shorts", "data"):
            if isinstance(parsed.get(key), list):
                parsed = parsed[key]
                break

    if not isinstance(parsed, list):
        raise ValueError("Estrutura JSON retornada pelo Gemini não é uma lista de segmentos.")

    return [item for item in parsed if isinstance(item, dict)]


def _normalize_cuts(
    raw_items: list[dict[str, Any]],
    min_sec: int,
    max_sec: int,
    max_cuts: int,
    max_end_sec: float | None = None,
) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for item in raw_items:
        try:
            start = float(item.get("start", item.get("start_sec", item.get("inicio", 0.0))))
            end = float(item.get("end", item.get("end_sec", item.get("fim", 0.0))))
        except (TypeError, ValueError):
            continue

        start = max(0.0, start)
        if max_end_sec is not None and max_end_sec > 0:
            end = min(end, max_end_sec)

        if end <= start:
            continue

        duration = end - start
        if duration < min_sec:
            end = start + min_sec
            if max_end_sec is not None and max_end_sec > 0:
                end = min(end, max_end_sec)
            duration = end - start

        if duration > max_sec:
            end = start + max_sec
            duration = end - start

        if duration < min_sec or duration > max_sec + 0.5:
            continue

        title = _strip_forbidden_word(
            str(item.get("title") or item.get("titulo") or "Reflexão sobre IA e Humanidade")
        )[:90]
        hook = _strip_forbidden_word(str(item.get("hook") or item.get("gancho") or ""))[:120]
        description = _strip_forbidden_word(
            str(
                item.get("description")
                or item.get("descricao")
                or "Análise sobre a interação entre inteligência artificial, ciência e adaptação humana — Radar Cognitivo (@radarcognitivo.evolution_lab)."
            )
        )

        raw_tags = item.get("tags")
        tags: list[str] = []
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
                "duration": round(end - start, 2),
                "title": title,
                "hook": hook,
                "description": description,
                "tags": tags[:12],
                "reason": _strip_forbidden_word(str(item.get("reason") or "")),
            }
        )
        if len(normalized) >= max_cuts:
            break

    return normalized


def curate_cuts(
    transcript_data: dict[str, Any],
    output_dir: Path,
    min_sec: int = 25,
    max_sec: int = 60,
    max_cuts: int = 5,
    model_name: str = "gemini-3.8-flash",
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
    if not isinstance(segments, list) or not segments:
        raise ValueError("Transcrição não contém segmentos válidos para curadoria.")

    max_end_sec = max(
        (float(s.get("end", 0.0)) for s in segments if isinstance(s, dict)),
        default=None,
    )

    t0 = time.perf_counter()
    with track_step("Curadoria", f"modelo={model_name}, segmentos={len(segments)}"):
        formatted_text = _format_transcript_for_prompt(segments, max_chars=25000)
        print(f"[Curadoria] Tamanho do texto enviado: {len(formatted_text):,} caracteres.", flush=True)

        prompt = f"""Você é o curador editorial do canal **Radar Cognitivo** (@radarcognitivo.evolution_lab).
Analise a transcrição timestampada abaixo e selecione até {max_cuts} trechos autossuficientes para vídeos curtos (formato vertical 9:16).

Foco temático obrigatório:
- Priorize fortemente: {topic_focus}.
- Cada trecho deve ter duração entre {min_sec}s e {max_sec}s, com começo e fim coerentes (sem cortar frases no meio).
- Nunca use a palavra "cortes" (nem no singular nem no plural) em title, hook, description ou tags.
- Escreva em português natural, claro e instigante.

Retorne EXCLUSIVAMENTE um JSON array com objetos no formato:
[
  {{
    "start": 120.5,
    "end": 168.0,
    "title": "Título curto e direto (até 80 caracteres)",
    "hook": "Frase de abertura de alto impacto",
    "description": "Resumo breve conectando o trecho ao tema central",
    "tags": ["inteligencia artificial", "humanidade", "neurociencia"],
    "reason": "Por que este trecho é relevante"
  }}
]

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
            max_attempts=4,
            base_delay_sec=4.0,
        )

        raw_items = _extract_json_array(raw_output)
        cuts = _normalize_cuts(
            raw_items=raw_items,
            min_sec=min_sec,
            max_sec=max_sec,
            max_cuts=max_cuts,
            max_end_sec=max_end_sec,
        )

        if not cuts:
            raise ValueError("Nenhum trecho válido dentro da janela de duração foi retornado pela curadoria.")

        cache_path.write_text(json.dumps(cuts, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        f"[Curadoria] {len(cuts)} trechos salvos em {cache_path} "
        f"({format_duration(time.perf_counter() - t0)}) | {get_resource_snapshot()}",
        flush=True,
    )
    return cuts
