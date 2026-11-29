import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.monitor import format_duration, get_resource_snapshot, track_step

START_MARKER = "<!-- RADAR_SCOUT_TOPICS_START -->"
END_MARKER = "<!-- RADAR_SCOUT_TOPICS_END -->"

# Remove qualquer bloco antigo (mesmo colado após '---' ou no meio do documento)
BLOCK_RE = re.compile(
    r"(?:\r?\n)?---[ \t]*<!-- RADAR_SCOUT_TOPICS_START -->.*?<!-- RADAR_SCOUT_TOPICS_END -->"
    r"|<!-- RADAR_SCOUT_TOPICS_START -->.*?<!-- RADAR_SCOUT_TOPICS_END -->",
    re.DOTALL,
)


def _build_flow_diagram() -> str:
    return (
        "```mermaid\n"
        "flowchart TD\n"
        '    subgraph Fontes["🌐 Fontes Multiformato"]\n'
        '        RSS["📰 Feeds RSS / Atom"]\n'
        '        YT["🎙️ YouTube via yt-dlp (sem baixar mídia)"]\n'
        "    end\n\n"
        '    subgraph Scout["🧭 src/scout.py — scan_topics()"]\n'
        '        FMT["🏷️ Formato: notícia, podcast, entrevista, palestra, declaração"]\n'
        '        AXIS["🎯 4 Eixos: Ciência · Tecnologia · Neurociência · Adaptação Humana à IA"]\n'
        '        DEDUP["🔁 Filtro e Deduplicação (_term_matches + radar_seen.json)"]\n'
        "    end\n\n"
        '    subgraph Saidas["📦 Artefatos em temp/"]\n'
        '        TOPICS["📄 temp/radar_topics.json (ranqueado)"]\n'
        '        CAND["🎬 temp/radar_candidates.json"]\n'
        "    end\n\n"
        "    RSS --> FMT\n"
        "    YT --> FMT\n"
        "    FMT --> AXIS --> DEDUP\n"
        "    DEDUP --> TOPICS\n"
        "    DEDUP --> CAND\n\n"
        "    style Fontes fill:#2b2d42,color:#fff,stroke:#d4af37,stroke-width:2px\n"
        "    style Scout fill:#1b4332,color:#fff,stroke:#d4af37,stroke-width:2px\n"
        "    style Saidas fill:#2d6a4f,color:#fff,stroke:#d4af37,stroke-width:2px\n"
        "```"
    )


def _build_section_block(doc_name: str, updated_at_iso: str) -> str:
    header = (
        f"## 🧭 Monitoramento de Assuntos e Eixos Temáticos (`src/scout.py`)\n\n"
        f"> **Radar Cognitivo** (`@radarcognitivo.evolution_lab`) · Atualizado em `{updated_at_iso}`\n\n"
    )

    if doc_name == "architecture.md":
        body = _build_flow_diagram()
    elif doc_name == "operations.md":
        body = (
            "### 📊 Mapa Rápido de Eixos, Formatos e Saídas\n\n"
            "| Dimensão | Cobertura no `src/scout.py` |\n"
            "| :--- | :--- |\n"
            "| **Eixos Temáticos** | Ciência · Tecnologia · Neurociência · Adaptação Humana à IA |\n"
            "| **Formatos** | Notícias, Podcasts, Entrevistas, Palestras e Declarações |\n"
            "| **Saídas (`temp/`)** | `radar_topics.json` · `radar_candidates.json` · `radar_seen.json` |"
        )
    else:
        body = (
            "- **Eixos Temáticos:** Ciência, Tecnologia, Neurociência e Adaptação Humana à Inteligência Artificial.\n"
            "- **Formatos:** Notícias (RSS/Atom), Podcasts, Entrevistas, Palestras e Declarações (via `yt-dlp`, sem baixar mídia).\n"
            "- **Saídas (`temp/`):** `radar_topics.json`, `radar_candidates.json` e `radar_seen.json`."
        )

    return f"{START_MARKER}\n{header}{body}\n{END_MARKER}"


def _ensure_closed_mermaid_before_end(text: str) -> str:
    open_idx = text.rfind("```mermaid")
    if open_idx == -1:
        return text
    close_idx = text.rfind("\n```", open_idx)
    if close_idx == -1:
        return text.rstrip("\r\n") + "\n\n```"
    return text


def _upsert_marked_block(content: str, block: str) -> str:
    # Apaga qualquer bloco antigo onde quer que ele esteja no arquivo
    cleaned = BLOCK_RE.sub("", content)
    # Só separa '---' quando estiver colado no fim de um bloco de código ou regra de estilo
    cleaned = re.sub(r"(```[^\r\n]*|stroke-width:2px)---", r"\1\n\n---", cleaned)
    cleaned = cleaned.rstrip()
    # Remove separador '---' solto no final antes de validar o fechamento do mermaid e anexar o bloco
    cleaned = re.sub(r"(?:\r?\n)+---\s*$", "", cleaned).rstrip()
    cleaned = _ensure_closed_mermaid_before_end(cleaned)

    if not cleaned:
        return f"{block}\n"
    return f"{cleaned}\n\n---\n\n{block}\n"


def update_documentation(root_dir: Path = ROOT_DIR) -> list[Path]:
    targets = [
        root_dir / "README.md",
        root_dir / "docs" / "architecture.md",
        root_dir / "docs" / "operations.md",
    ]
    updated_at_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    updated_files: list[Path] = []

    t0 = time.perf_counter()
    with track_step("Atualização de Documentação Visual", f"arquivos={len(targets)}"):
        for target in targets:
            if not target.exists():
                print(f"[Docs] Aviso: arquivo não encontrado, ignorado: {target}", flush=True)
                continue

            original = target.read_text(encoding="utf-8")
            block = _build_section_block(target.name, updated_at_iso)
            updated = _upsert_marked_block(original, block)
            if updated != original:
                target.write_text(updated, encoding="utf-8")
                updated_files.append(target)
                print(f"[Docs] Atualizado: {target.relative_to(root_dir)}", flush=True)
            else:
                print(f"[Docs] Sem alteração: {target.relative_to(root_dir)}", flush=True)

        summary_path = root_dir / "temp" / "docs_update_last.json"
        summary_path.parent.mkdir(parents=True, exist_ok=True)
        summary_path.write_text(
            json.dumps(
                {
                    "updated_at": updated_at_iso,
                    "updated_files": [str(p.relative_to(root_dir)) for p in updated_files],
                    "snapshot": get_resource_snapshot(),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

    print(
        f"[Docs] Concluído ({len(updated_files)} arquivo(s) alterado(s)) "
        f"em {format_duration(time.perf_counter() - t0)} | {get_resource_snapshot()}",
        flush=True,
    )
    return updated_files


def main() -> None:
    update_documentation()


if __name__ == "__main__":
    main()