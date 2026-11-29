# Atalhos e Produtividade no Terminal — Radar Cognitivo

![Ambiente](https://img.shields.io/badge/Shell-Bash_WSL_2-2E7D32?style=for-the-badge&logo=gnubash&logoColor=white)
![Diretório](https://img.shields.io/badge/Workspace-radar--cognitivo-3776AB?style=for-the-badge)
![Produtividade](https://img.shields.io/badge/Fluxo-CLI_Rápido-D4AF37?style=for-the-badge&labelColor=1F2421)

Referência dos atalhos (`aliases`) configurados no ambiente WSL 2 (Ubuntu) para agilizar a navegação, ativação do ambiente virtual `.venv`, execução de testes e operação do agente **Radar Cognitivo** (`@radarcognitivo.evolution_lab`).

---

## Sumário

- [Aliases de Navegação e Ambiente](#aliases-de-navegação-e-ambiente)
- [Aliases de Pipeline e Testes](#aliases-de-pipeline-e-testes)
- [Instalação e Atualização no `~/.bashrc`](#instalação-e-atualização-no-bashrc)
- [Navegação da Documentação](#navegação-da-documentação)

---

## Aliases de Navegação e Ambiente

| Alias | Comando Expandido | Finalidade |
| :--- | :--- | :--- |
| `rc-dir` | `cd ~/IA_Projects/Agentes_IA/radar-cognitivo` | Vai direto para a raiz do repositório no WSL 2 |
| `rc-env` | `cd ~/IA_Projects/Agentes_IA/radar-cognitivo && source .venv/bin/activate` | Entra no projeto e ativa o ambiente virtual Python 3.12 |
| `rc-code` | `cd ~/IA_Projects/Agentes_IA/radar-cognitivo && code .` | Abre o workspace diretamente no VS Code conectado ao WSL 2 |

---

## Aliases de Pipeline e Testes

| Alias | Comando Expandido | Finalidade |
| :--- | :--- | :--- |
| `rc-test` | `python3 -m unittest discover -s scripts/tests -p "test_*.py" -v` | Executa toda a suíte de testes unitários e de segurança |
| `rc-run` | `python3 main.py --skip-publish --cleanup-raw-video` | Base para processar um episódio (`rc-run <URL_OU_ID>`) sem publicar e limpando o vídeo bruto |
| `rc-pub` | `python3 src/publish_select.py` | Abre o seletor interativo para enviar apenas os cortes aprovados (`unlisted` por padrão) |
| `rc-status` | `git status -sb && git log --oneline -n 5` | Exibe o status da branch atual e os últimos 5 commits |

---

## Instalação e Atualização no `~/.bashrc`

<details>
<summary><strong>Clique para ver o bloco pronto para adicionar ao <code>~/.bashrc</code></strong></summary>

Adicione o bloco abaixo ao final do seu arquivo `~/.bashrc` no Ubuntu (WSL 2) e recarregue com `source ~/.bashrc`:

```bash
# === Radar Cognitivo (@radarcognitivo.evolution_lab) ===
alias rc-dir='cd ~/IA_Projects/Agentes_IA/radar-cognitivo'
alias rc-env='cd ~/IA_Projects/Agentes_IA/radar-cognitivo && source .venv/bin/activate'
alias rc-code='cd ~/IA_Projects/Agentes_IA/radar-cognitivo && code .'
alias rc-test='python3 -m unittest discover -s scripts/tests -p "test_*.py" -v'
alias rc-run='python3 main.py --skip-publish --cleanup-raw-video'
alias rc-pub='python3 src/publish_select.py'
alias rc-status='git status -sb && git log --oneline -n 5'
