import json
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


def _build_flow_diagram() -> str:
    return """```mermaid
flowchart TD
    subgraph Fontes["🌐 Fontes Multiformato"]
        RSS["📰 Feeds RSS / Atom"]
        YT["🎙️ YouTube via yt-dlp (sem baixar mídia)"]
    end

    subgraph Scout["🧭 src/scout.py — scan_topics()"]
        FMT["🏷️ Formato: notícia, podcast, entrevista, palestra, declaração"]
        AXIS["🎯 4 Eixos: Ciência · Tecnologia · Neurociência · Adaptação Humana à IA"]
        DEDUP["🔁 Filtro e Deduplicação (_term_matches + radar_seen.json)"]
    end

    subgraph Saidas["📦 Artefatos em temp/"]
        TOPICS["📄 temp/radar_topics.json (ranqueado)"]
        CAND["🎬 temp/radar_candidates.json"]
    end

    RSS --> FMT
    YT --> FMT
    FMT --> AXIS --> DEDUP
    DEDUP --> TOPICS
    DEDUP --> CAND

    style Fontes fill:#2b2d42,color:#fff,stroke:#d4af37,stroke-width:2px
    style Scout fill:#1b4332,color:#fff,stroke:#d4af37,stroke-width:2px
    style Saidas fill:#2d6a4f,color:#fff,stroke:#d4af37,stroke-width:2px
```"""


def _build_section_block(doc_name: str, updated_at_iso: str) -> str:
    header = (
        f"## 🧭 Monitoramento de Assuntos e Eixos Temáticos (`src/scout.py`)\n\n"
        f"> **Radar Cognitivo** (`@radarcognitivo.evolution_lab`) · Atualizado em `{updated_at_iso}`\n\n"
    )
    diagram = _build_flow_diagram()

    if doc_name == "operations.md":
        matrix = (
            "\n\n### 📊 Mapa Rápido de Eixos, Formatos e Saídas\n\n"
            "| Dimensão | Cobertura no `src/scout.py` |\n"
            "| :--- | :--- |\n"
            "| **Eixos Temáticos** | Ciência · Tecnologia · Neurociência · Adaptação Humana à IA |\n"
            "| **Formatos** | Notícias, Podcasts, Entrevistas, Palestras e Declarações |\n"
            "| **Saídas (`temp/`)** | `radar_topics.json` · `radar_candidates.json` · `radar_seen.json` |\n"
        )
        return f"{START_MARKER}\n{header}{diagram}{matrix}\n{END_MARKER}"

    return f"{START_MARKER}\n{header}{diagram}\n{END_MARKER}"


def _upsert_marked_block(content: str, block: str) -> str:
    if START_MARKER in content and END_MARKER in content:
        start_idx = content.index(START_MARKER)
        end_idx = content.index(END_MARKER) + len(END_MARKER)
        return content[:start_idx] + block + content[end_idx:]

    separator = "\n\n---\n\n" if not content.endswith("\n") else "\n---\n\n"
    return f"{content}{separator}{block}\n"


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