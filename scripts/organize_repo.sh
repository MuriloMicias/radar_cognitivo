#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$REPO_DIR"

echo "=== Organizando arquitetura do Radar Cognitivo em: $REPO_DIR ==="

# 1. Cria diretórios da estrutura limpa
mkdir -p src scripts/tests temp output
touch src/__init__.py scripts/__init__.py scripts/tests/__init__.py

# 2. Move scripts de teste (exceto test_publisher.py, que será recriado padronizado em scripts/tests/)
for f in test_*.py; do
  [ -e "$f" ] || continue
  if [ "$f" = "test_publisher.py" ]; then
    rm -f "$f"
    continue
  fi
  mv -f "$f" "scripts/tests/$f"
  echo "[Movido] $f -> scripts/tests/$f"
done

# 3. Garante que scripts em scripts/tests/ encontrem a raiz do projeto no sys.path
for tf in scripts/tests/*.py; do
  [ -e "$tf" ] || continue
  if ! grep -q "parents\[2\]" "$tf"; then
    tmp_file="$(mktemp)"
    cat <<'EOF' > "$tmp_file"
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

EOF
    cat "$tf" >> "$tmp_file"
    mv "$tmp_file" "$tf"
    echo "[Path] Ajustado sys.path em $tf"
  fi
done

# 4. Atualiza .gitignore sem duplicar entradas
touch .gitignore
for entry in ".env" "client_secret.json" "token.json" "temp/" "output/" "__pycache__/" "*.pyc" ".pytest_cache/"; do
  if ! grep -qxF "$entry" .gitignore; then
    echo "$entry" >> .gitignore
  fi
done
echo "[Git] .gitignore atualizado"

# 5. Aplica ajustes públicos (sem "cortes", Radar Cognitivo, progresso de upload e agendamento 18h BRT) no src/publisher.py
cat <<'EOF' > src/publisher.py
import json
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

from src.monitor import format_duration, get_resource_snapshot, track_step

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
]


def get_youtube_service(
    client_secrets_path: Path = Path("client_secret.json"),
    token_path: Path = Path("token.json"),
):
    """Autentica via OAuth 2.0 e retorna o cliente da YouTube Data API v3."""
    creds: Credentials | None = None

    if token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not client_secrets_path.exists():
                raise FileNotFoundError(
                    f"Arquivo de credenciais não encontrado: {client_secrets_path}. "
                    "Baixe o OAuth Desktop JSON no Google Cloud Console."
                )
            flow = InstalledAppFlow.from_client_secrets_file(str(client_secrets_path), SCOPES)
            creds = flow.run_local_server(port=0, open_browser=False)

        token_path.write_text(creds.to_json(), encoding="utf-8")

    return build("youtube", "v3", credentials=creds)


def _sanitize_public_text(text: str) -> str:
    """Remove referências públicas à palavra 'cortes' ou 'corte'."""
    cleaned = re.sub(r"\bcortes?\b", "", text, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" -—:|")
    return cleaned


def _build_short_title(cut: dict[str, Any], index: int) -> str:
    raw_base = str(cut.get("titulo") or cut.get("gancho") or f"Radar Cognitivo — Síntese {index:02d}")
    raw_title = _sanitize_public_text(raw_base) or f"Radar Cognitivo — Síntese {index:02d}"
    suffix = " #Shorts"
    max_len = 100
    if suffix.lower() not in raw_title.lower():
        if len(raw_title) + len(suffix) > max_len:
            raw_title = raw_title[: max_len - len(suffix) - 1].rstrip() + "…"
        return f"{raw_title}{suffix}"
    return raw_title[:max_len]


def _build_short_description(cut: dict[str, Any], source_url: str | None = None) -> str:
    desc = _sanitize_public_text(str(cut.get("descricao", "")))
    hook = _sanitize_public_text(str(cut.get("gancho", "")))
    lines: list[str] = []

    if hook:
        lines.append(hook)
    if desc and desc not in hook:
        lines.append(desc)

    lines.append("")
    lines.append("Radar Cognitivo (@radarcognitivo.evolution_lab) — neurociência, IA e adaptação humana.")
    if source_url:
        lines.append(f"Episódio completo: {source_url}")

    if "#Shorts" not in "\n".join(lines):
        lines.append("#Shorts #RadarCognitivo #InteligenciaArtificial #Neurociencia #Humanidade")

    return "\n".join(lines).strip()[:4900]


def _load_publish_log(log_path: Path) -> dict[str, Any]:
    if log_path.exists():
        with log_path.open("r", encoding="utf-8") as f:
            return json.load(f)
    return {"published": {}}


def _save_publish_log(log_path: Path, data: dict[str, Any]) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _add_video_to_playlist(youtube: Any, playlist_id: str, video_id: str) -> None:
    youtube.playlistItems().insert(
        part="snippet",
        body={
            "snippet": {
                "playlistId": playlist_id,
                "resourceId": {
                    "kind": "youtube#video",
                    "videoId": video_id,
                },
            }
        },
    ).execute()


def publish_cuts(
    video_files: list[str],
    cuts: list[dict[str, Any]],
    privacy_status: str = "private",
    schedule_interval_hours: float = 0.0,
    schedule_hour_brt: int = 18,
    source_url: str | None = None,
    playlist_id: str | None = None,
    category_id: str = "28",  # 28 = Science & Technology
    log_path: Path = Path("temp/published_log.json"),
    client_secrets_path: Path = Path("client_secret.json"),
    token_path: Path = Path("token.json"),
) -> list[dict[str, Any]]:
    """Envia os vídeos renderizados para o YouTube, mostra progresso e registra histórico."""
    if not video_files:
        print("[Publicação] Nenhum vídeo para enviar.", flush=True)
        return []

    log_data = _load_publish_log(log_path)
    published_map: dict[str, Any] = log_data.setdefault("published", {})
    results: list[dict[str, Any]] = []

    with track_step("Publicação YouTube", f"videos={len(video_files)}, status={privacy_status}"):
        youtube = get_youtube_service(client_secrets_path, token_path)

        brt = timezone(timedelta(hours=-3))
        now_brt = datetime.now(brt)
        first_slot_brt = now_brt.replace(hour=schedule_hour_brt, minute=0, second=0, microsecond=0)
        if first_slot_brt <= now_brt + timedelta(minutes=15):
            first_slot_brt += timedelta(days=1)
        base_schedule = first_slot_brt.astimezone(timezone.utc)

        for idx, video_str in enumerate(video_files, 1):
            video_path = Path(video_str)
            if not video_path.exists():
                print(f"[Publicação] Arquivo não encontrado, pulando: {video_path}", flush=True)
                continue

            file_key = str(video_path.resolve())
            if file_key in published_map:
                prev = published_map[file_key]
                print(
                    f"[Publicação] {video_path.name} já publicado anteriormente "
                    f"(ID: {prev.get('video_id')}). Pulando...",
                    flush=True,
                )
                results.append(prev)
                continue

            cut = cuts[idx - 1] if idx - 1 < len(cuts) else {}
            title = _build_short_title(cut, idx)
            description = _build_short_description(cut, source_url=source_url)
            tags = [
                "Shorts",
                "Radar Cognitivo",
                "Inteligencia Artificial",
                "Neurociencia",
                "Humanidade",
                "Adaptacao Humana",
            ]

            status_body: dict[str, Any] = {
                "privacyStatus": privacy_status,
                "selfDeclaredMadeForKids": False,
            }

            if schedule_interval_hours > 0:
                publish_dt = base_schedule + timedelta(hours=schedule_interval_hours * (idx - 1))
                status_body["privacyStatus"] = "private"
                status_body["publishAt"] = publish_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

            body = {
                "snippet": {
                    "title": title,
                    "description": description,
                    "tags": tags,
                    "categoryId": category_id,
                },
                "status": status_body,
            }

            upload_t0 = time.perf_counter()
            print(
                f"[Publicação] Enviando {idx}/{len(video_files)}: {video_path.name} "
                f"('{title}') | {get_resource_snapshot()}",
                flush=True,
            )

            media = MediaFileUpload(
                str(video_path),
                mimetype="video/mp4",
                chunksize=1024 * 1024,
                resumable=True,
            )
            request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

            response = None
            while response is None:
                status, response = request.next_chunk()
                if status:
                    pct = int(status.progress() * 100)
                    print(f"[Publicação] Progresso ({video_path.name}): {pct}%", flush=True)

            video_id = response.get("id")
            if video_id and playlist_id:
                try:
                    _add_video_to_playlist(youtube, playlist_id, video_id)
                except Exception as pl_exc:
                    print(f"[Publicação] Aviso ao adicionar na playlist: {pl_exc}", flush=True)

            record = {
                "video_id": video_id,
                "url": f"https://www.youtube.com/shorts/{video_id}" if video_id else None,
                "title": title,
                "privacy_status": status_body["privacyStatus"],
                "publish_at": status_body.get("publishAt"),
                "published_at": datetime.now(timezone.utc).isoformat(),
            }
            published_map[file_key] = record
            _save_publish_log(log_path, log_data)
            results.append(record)

            print(
                f"[Publicação] Concluído ({format_duration(time.perf_counter() - upload_t0)}) -> "
                f"{record['url']}",
                flush=True,
            )

    return results
EOF
echo "[Atualizado] src/publisher.py"

# 6. Cria scripts/tests/test_publisher.py pronto para agendar 1 vídeo/dia (18h BRT)
cat <<'EOF' > scripts/tests/test_publisher.py
import glob
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.monitor import format_duration, get_resource_snapshot
from src.publisher import publish_cuts


def main() -> None:
    t0 = time.perf_counter()
    print(f"[Teste Publicação Diária] Início | {get_resource_snapshot()}", flush=True)

    video_files = sorted(glob.glob(str(ROOT_DIR / "output/*.mp4")))
    if not video_files:
        raise FileNotFoundError("Nenhum .mp4 encontrado em output/")

    cuts_files = sorted(glob.glob(str(ROOT_DIR / "temp/*_cuts.json")))
    cuts = json.loads(Path(cuts_files[-1]).read_text(encoding="utf-8")) if cuts_files else []

    published = publish_cuts(
        video_files=video_files,
        cuts=cuts,
        privacy_status="private",
        schedule_interval_hours=24.0,  # 1 vídeo por dia às 18h00 BRT
        schedule_hour_brt=18,
        source_url="https://www.youtube.com/watch?v=ZZLHX7HZaHs",
    )

    brt = timezone(timedelta(hours=-3))
    print(f"\nVídeos processados ({len(published)}):")
    for item in published:
        pub_utc = item.get("publish_at")
        if pub_utc:
            dt_brt = (
                datetime.strptime(pub_utc, "%Y-%m-%dT%H:%M:%SZ")
                .replace(tzinfo=timezone.utc)
                .astimezone(brt)
            )
            when_str = dt_brt.strftime("%d/%m/%Y às %H:%M (BRT)")
        else:
            when_str = str(item.get("privacy_status"))
        print(f" - {item.get('title')} | {when_str} | {item.get('url')}")

    print(
        f"\n[Teste Publicação Diária] Concluído em {format_duration(time.perf_counter() - t0)} "
        f"| {get_resource_snapshot()}",
        flush=True,
    )


if __name__ == "__main__":
    main()
EOF
echo "[Criado] scripts/tests/test_publisher.py"

# 7. Se configure_channel.py existir na raiz, remove "cortes" dos textos públicos
if [ -f "configure_channel.py" ]; then
  python3 - <<'PY'
from pathlib import Path
import re

p = Path("configure_channel.py")
text = p.read_text(encoding="utf-8")
text = text.replace("IA e Humanidade — Cortes", "IA e Humanidade")
text = re.sub(r"\bcortes?\b", "sínteses", text, flags=re.IGNORECASE)
p.write_text(text, encoding="utf-8")
print("[Atualizado] configure_channel.py")
PY
fi

echo "=== Organização concluída com sucesso ==="