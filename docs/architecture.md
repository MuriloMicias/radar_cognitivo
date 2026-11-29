# Arquitetura do Pipeline — Radar Cognitivo

O **Radar Cognitivo** (`@radarcognitivo.evolution_lab`) utiliza um pipeline modular em Python 3.12 no WSL 2 para descobrir episódios longos, transcrever áudios, selecionar trechos temáticos sobre ciência, tecnologia, neurociência e adaptação humana à IA, renderizar vídeos verticais (9:16) e publicar sob demanda no YouTube.

## Estrutura de diretórios

- `main.py`: ponto de entrada CLI que coordena descoberta, transcrição, curadoria, edição, limpeza opcional e publicação.
- `src/`:
  - `scout.py`: busca candidatos via `yt-dlp` (`--flat-playlist`), filtra duração e deduplica usando `temp/radar_seen.json`.
  - `downloader.py`: baixa áudio (`.mp3`) ou vídeo (`.mp4`) para `temp/`.
  - `transcriber.py`: divide o áudio em blocos, transcreve com `faster-whisper` e salva `temp/<stem>_transcript.json`.
  - `curator.py`: envia a transcrição para a API Gemini via REST, normaliza durações, remove a palavra 'cortes' e grava `temp/<stem>_cuts.json`.
  - `editor.py`: gera legendas/gancho em `.ass` e renderiza `<stem>_corte_XX.mp4` em `1080x1920` (9:16) via `ffmpeg`.
  - `publisher.py`: envia os vídeos pela YouTube Data API v3 e registra o histórico em `temp/published_log.json`.
  - `publish_select.py`: interface interativa para selecionar e publicar vídeos renderizados em `output/`.
  - `monitor.py`: registra duração das etapas e telemetria de RAM do processo, RAM livre no WSL e `Load1m`.
- `scripts/tests/`: suíte de testes automatizados (`test_pipeline_modules.py`).
- `assets/branding/`: identidade visual do canal (`logo_radar_cognitivo.jpg` e `bunner_youtube_radar_cognitivo.jpeg`).
- `docs/`: documentação técnica e operacional do projeto.

## Contrato de dados (`*_cuts.json`)

Campos padronizados por trecho: `start`, `end`, `duration`, `title`, `hook`, `description`, `tags` e `reason` (com compatibilidade de leitura para chaves legadas `inicio`, `fim`, `gancho`, `titulo` e `descricao`).
