# Aliases Operacionais (`~/.bashrc`)

Configure seus atalhos no `~/.bashrc` apontando para `~/IA_Projects/Agentes_IA/radar-cognitivo` e para o `.venv`:

- `rc-scout`: `python3 main.py --scout-only`
- `rc-publicar`: `python3 src/publish_select.py`
- `rc-test`: `python3 -m unittest -v scripts/tests/test_pipeline_modules.py`

Recarregue o ambiente após editar o `~/.bashrc` com `source ~/.bashrc`.
