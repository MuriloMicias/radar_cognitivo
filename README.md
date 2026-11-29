# Radar Cognitivo

![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)
![YouTube](https://img.shields.io/badge/YouTube-Data_API_v3-FF0000?style=for-the-badge&logo=youtube&logoColor=white)
![Gemini](https://img.shields.io/badge/Curadoria-Gemini_API-4285F4?style=for-the-badge&logo=google&logoColor=white)
![Status](https://img.shields.io/badge/Versão-v0.1.0-2E7D32?style=for-the-badge)

Agente automatizado em Python para coleta, transcrição, curadoria temática, edição vertical (`9:16`) e publicação no YouTube — dedicado a **ciência, tecnologia, neurociência e adaptação humana à inteligência artificial**.

> **Canal oficial:** [Radar Cognitivo (`@radarcognitivo.evolution_lab`)](https://www.youtube.com/@radarcognitivo.evolution_lab)

---

## Sumário

- [Pipeline de Execução](#pipeline-de-execução)
- [Arquitetura do Repositório](#arquitetura-do-repositório)
- [Segurança e Boas Práticas](#segurança-e-boas-práticas)
- [Documentação Complementar](#documentação-complementar)
- [Monitoramento de Assuntos e Eixos Temáticos](#monitoramento-de-assuntos-e-eixos-temáticos)
- [Guia Rápido de Uso](#guia-rápido-de-uso)

---

## Pipeline de Execução

| Etapa | Módulo | Ferramenta / API | Entrada | Saída |
| :--- | :--- | :--- | :--- | :--- |
| **1. Coleta** | `src/downloader.py` | `yt-dlp` | URL / ID do episódio | Áudio/vídeo bruto em `temp/` |
| **2. Transcrição** | `src/transcriber.py` | `faster-whisper` | Mídia bruta | Transcrição com timestamps em `temp/` |
| **3. Curadoria** | `src/curator.py` | Gemini API | Transcrição | JSON de trechos (`*_cuts.json`) em `temp/` |
| **4. Edição (`9:16`)** | `src/editor.py` | `ffmpeg` | Vídeo + `*_cuts.json` | Shorts verticais `.mp4` em `output/` |
| **5. Publicação** | `src/publisher.py` / `src/publish_select.py` | YouTube Data API v3 (OAuth 2.0) | Vídeos de `output/` | Upload (`unlisted` por padrão) + log em `temp/` |

---

## Arquitetura do Repositório

| Caminho | Tipo | Responsabilidade |
| :--- | :--- | :--- |
| `main.py` | Orquestrador | Executa o pipeline completo ou parcial via CLI |
| `config.json` | Configuração | Parâmetros de modelo, formato de vídeo e regras de curadoria |
| `requirements.txt` | Dependências | Pacotes Python necessários para o ambiente `.venv` |
| `src/` | Código-fonte | Módulos isolados de download, transcrição, curadoria, edição e publicação |
| `scripts/tests/` | Testes | Suíte `unittest` cobrindo módulos do pipeline e regras de segurança |
| `docs/` | Documentação | Guias de arquitetura, operação, aliases e identidade visual |
| `assets/branding/` | Identidade Visual | Avatar e banner do canal (paleta cinza, verde e dourado) |

---

## Segurança e Boas Práticas

| Artefato | Status no Git | Proteção Aplicada |
| :--- | :--- | :--- |
| `.env` | Ignorado (`.gitignore`) | Armazena chaves locais (`GEMINI_API_KEY`) com permissão `600` |
| `client_secret.json` | Ignorado (`.gitignore`) | Credencial OAuth 2.0 do projeto GCP com permissão `600` |
| `token.json` | Ignorado (`.gitignore`) | Token de sessão do canal gerado localmente com permissão `600` |
| `temp/` e `output/` | Ignorado (`.gitignore`) | Arquivos temporários, caches JSON, logs e vídeos renderizados |
| `.venv/` | Ignorado (`.gitignore`) | Ambiente virtual Python local |

---

## Documentação Complementar

| Documento | Descrição |
| :--- | :--- |
| [`docs/architecture.md`](docs/architecture.md) | Fluxo detalhado entre módulos e decisões técnicas |
| [`docs/operations.md`](docs/operations.md) | Procedimentos de execução, quotas e manutenção do pipeline |
| [`docs/aliases.md`](docs/aliases.md) | Atalhos de terminal configurados para produtividade no WSL 2 |
| [`docs/branding.md`](docs/branding.md) | Diretrizes editoriais, paleta de cores e posicionamento do canal |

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
<!-- RADAR_SCOUT_TOPICS_END -->

## Guia Rápido de Uso

### 1. Preparação do Ambiente

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```