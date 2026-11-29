# Guia Operacional — Radar Cognitivo

## Pré-requisitos

- Ambiente virtual Python (`.venv`) no WSL 2 com `ffmpeg`, `ffprobe` e `yt-dlp` instalados.
- Variável `GEMINI_API_KEY` (ou `GOOGLE_API_KEY`) configurada no `.env`.
- Credenciais OAuth Desktop (`client_secret.json`) e `token.json` locais (ignoradas pelo Git).

## Fluxo de execução

1. **Descoberta sem gasto de cota:** `python3 main.py --scout-only`
2. **Curadoria e renderização local sem publicar:** `python3 main.py --url "<URL>" --skip-publish --cleanup-raw-video`
3. **Revisão e publicação seletiva:** inspecione os `.mp4` em `output/` e execute `python3 src/publish_select.py`.

## Cota (HTTP 429) e testes

- Em erro `HTTP 429` de cota esgotada, `src/curator.py` interrompe imediatamente sem novas tentativas.
- Valide o pipeline antes de commits com: `python3 -m unittest -v scripts/tests/test_pipeline_modules.py`
