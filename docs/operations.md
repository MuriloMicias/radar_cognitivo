# Guia Operacional — Radar Cognitivo

![Operação](https://img.shields.io/badge/Operação-Runbook_CLI-2E7D32?style=for-the-badge)
![Ambiente](https://img.shields.io/badge/WSL_2-Ubuntu_Python_3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Visibilidade](https://img.shields.io/badge/Padrão_Upload-unlisted-D4AF37?style=for-the-badge&labelColor=1F2421)

Manual de operação diária, execução do pipeline, gestão de cotas de API, controle de memória no WSL 2 e resolução de falhas do agente **Radar Cognitivo** (`@radarcognitivo.evolution_lab`).

---

## Sumário

- [Fluxo Operacional Recomendado](#fluxo-operacional-recomendado)
- [Checklist Pré-Execução](#checklist-pré-execução)
- [Comandos de Rotina](#comandos-de-rotina)
- [Gestão de Cotas e Memória (WSL 2)](#gestão-de-cotas-e-memória-wsl-2)
- [Troubleshooting Rápido](#troubleshooting-rápido)
- [Navegação da Documentação](#navegação-da-documentação)

---

## Fluxo Operacional Recomendado

```mermaid
flowchart LR
    A["1. Ativar .venv<br/>e validar testes"] --> B["2. Processar episodio<br/>(--skip-publish)"]
    B --> C["3. Revisar cortes<br/>em output/ e *_cuts.json"]
    C --> D["4. Publicar aprovados<br/>(unlisted via publish_select.py)"]
    D --> E["5. Revisar no YouTube Studio<br/>e agendar/publicar"]

    style A fill:#2b2d42,color:#fff,stroke:#d4af37,stroke-width:2px
    style D fill:#1b4332,color:#fff,stroke:#d4af37,stroke-width:2px
    style E fill:#2d6a4f,color:#fff,stroke:#d4af37,stroke-width:2px

---

<!-- RADAR_SCOUT_TOPICS_START -->
## 🧭 Monitoramento de Assuntos e Eixos Temáticos (`src/scout.py`)

> **Radar Cognitivo** (`@radarcognitivo.evolution_lab`) · Atualizado em `2026-11-29 21:17 UTC`

```mermaid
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
```

### 📊 Mapa Rápido de Eixos, Formatos e Saídas

| Dimensão | Cobertura no `src/scout.py` |
| :--- | :--- |
| **Eixos Temáticos** | Ciência · Tecnologia · Neurociência · Adaptação Humana à IA |
| **Formatos** | Notícias, Podcasts, Entrevistas, Palestras e Declarações |
| **Saídas (`temp/`)** | `radar_topics.json` · `radar_candidates.json` · `radar_seen.json` |

<!-- RADAR_SCOUT_TOPICS_END -->
