# Arquitetura e Fluxo de Trabalho — Radar Cognitivo

![Arquitetura](https://img.shields.io/badge/Arquitetura-Pipeline_Modular-3776AB?style=for-the-badge)
![Runtime](https://img.shields.io/badge/Ambiente-WSL_2_Ubuntu_3.9GB-E95420?style=for-the-badge&logo=ubuntu&logoColor=white)
![Formato](https://img.shields.io/badge/Saída-Shorts_9%3A16-2E7D32?style=for-the-badge)

Este documento detalha a estrutura interna, o fluxo de dados e as decisões técnicas do agente **Radar Cognitivo** (`@radarcognitivo.evolution_lab`).

---

## Sumário

- [Diagrama de Fluxo do Pipeline](#diagrama-de-fluxo-do-pipeline)
- [Mapa de Componentes e Responsabilidades](#mapa-de-componentes-e-responsabilidades)
- [Fluxo de Artefatos e Cache (`temp/` vs `output/`)](#fluxo-de-artefatos-e-cache-temp-vs-output)
- [Decisões Técnicas e Restrições de Ambiente](#decisões-técnicas-e-restrições-de-ambiente)
- [Navegação da Documentação](#navegação-da-documentação)

---

## Diagrama de Fluxo do Pipeline

```mermaid
flowchart TD
    A["Entrada: URL ou ID do Episodio"] --> B["main.py - Orquestrador CLI"]

    subgraph S1 ["1. Coleta"]
        B --> C["src/downloader.py (yt-dlp)"]
        C --> D[("temp/{ID}.mp4 - Midia Bruta")]
    end

    subgraph S2 ["2. Transcricao"]
        D --> E["src/transcriber.py (faster-whisper int8)"]
        E --> F[("temp/{ID}_transcript.json")]
    end

    subgraph S3 ["3. Curadoria Tematica"]
        F --> G["src/curator.py (Gemini API)"]
        G --> H[("temp/{ID}_cuts.json")]
    end

    subgraph S4 ["4. Edicao Vertical 9:16"]
        D --> I["src/editor.py (ffmpeg)"]
        H --> I
        I --> J[("output/{ID}_corte_XX.mp4")]
    end

    subgraph S5 ["5. Publicacao Controlada"]
        J --> K{"Modo de Envio"}
        K -->|Automatico| L["src/publisher.py (YouTube API v3)"]
        K -->|Seletivo| M["src/publish_select.py (Por Indice)"]
        L --> N["YouTube Studio - Visibilidade: unlisted"]
        M --> N
    end

    style A fill:#2b2d42,color:#fff,stroke:#d4af37,stroke-width:2px
    style B fill:#1b4332,color:#fff,stroke:#d4af37,stroke-width:2px
    style N fill:#2d6a4f,color:#fff,stroke:#d4af37,stroke-width:2px

```

---

<!-- RADAR_SCOUT_TOPICS_START -->
## 🧭 Monitoramento de Assuntos e Eixos Temáticos (`src/scout.py`)

> **Radar Cognitivo** (`@radarcognitivo.evolution_lab`) · Atualizado em `2026-11-29 21:54 UTC`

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
<!-- RADAR_SCOUT_TOPICS_END -->
