import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from src.curator import DEFAULT_TOPIC_FOCUS, curate_cuts
from src.downloader import download_episode
from src.editor import render_cuts
from src.monitor import get_resource_snapshot
from src.scout import DEFAULT_MAX_DURATION_SEC, DEFAULT_MIN_DURATION_SEC, discover_topics
from src.transcriber import transcribe_media


def _list_transcripts(temp_dir: Path) -> list[Path]:
    return sorted(temp_dir.glob("*_transcript.json"))


def _list_cuts_files(temp_dir: Path) -> list[Path]:
    return sorted(temp_dir.glob("*_cuts.json"))


def _pick_file(files: list[Path], label: str) -> Path | None:
    if not files:
        print(f"[Menu] Nenhum arquivo de {label} encontrado.")
        return None
    for idx, f in enumerate(files, start=1):
        size_kb = f.stat().st_size / 1024
        print(f"  [{idx}] {f.name} ({size_kb:.1f} KB)")
    choice = input(f"Escolha o número de {label} [1-{len(files)}] (Enter cancela): ").strip()
    if not choice:
        return None
    if choice.isdigit() and 1 <= int(choice) <= len(files):
        return files[int(choice) - 1]
    print("[Menu] Seleção inválida.")
    return None


def _resolve_transcript_path(tx_result: Any, audio_path: str | Path, temp_dir: Path) -> Path:
    if isinstance(tx_result, (str, Path)):
        return Path(tx_result)
    if isinstance(tx_result, dict):
        for key in ("transcript_path", "output_path", "path", "file_path", "json_path"):
            val = tx_result.get(key)
            if val:
                return Path(val)
        source_file = tx_result.get("source_file") or audio_path
        stem = Path(str(source_file)).stem
        candidate = temp_dir / f"{stem}_transcript.json"
        if candidate.exists():
            return candidate
    return temp_dir / f"{Path(str(audio_path)).stem}_transcript.json"


def _load_transcript(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Formato inválido em {path}")
    if not data.get("source_file"):
        stem = path.stem.removesuffix("_transcript")
        data["source_file"] = f"temp/{stem}.mp3"
    return data


def _preview_cuts(cuts_path: Path) -> None:
    if not cuts_path.exists():
        print(f"[Menu] Arquivo não encontrado: {cuts_path}")
        return
    cuts = json.loads(cuts_path.read_text(encoding="utf-8"))
    print(f"\n[Menu] Cortes em {cuts_path.name} ({len(cuts)} trecho(s)):")
    for idx, cut in enumerate(cuts, start=1):
        start = cut.get("start", 0.0)
        end = cut.get("end", 0.0)
        dur = round(float(end) - float(start), 1)
        print(f"  [{idx}] {start}s -> {end}s ({dur}s) | {cut.get('title', 'Sem título')}")
        if cut.get("hook"):
            print(f"      Hook: {cut['hook']}")


def _print_candidates(candidates: list[dict[str, Any]]) -> None:
    print(f"\n[Discovery] {len(candidates)} candidato(s) encontrado(s):")
    for idx, item in enumerate(candidates, start=1):
        dur = item.get("duration_human") or "N/D"
        canal = item.get("channel") or "N/D"
        print(f"  [{idx}] {item.get('title', 'Sem título')} [{dur}] — {canal}")
        print(f"      URL: {item.get('url')}")


def run_interactive_menu(
    temp_dir: Path = Path("temp"),
    output_dir: Path = Path("output"),
    default_model: str = "gemini-3.1-flash-lite",
) -> None:
    temp_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    state: dict[str, Any] = {
        "url": "",
        "model": default_model,
        "transcript_path": None,
        "cuts_path": None,
        "cleanup_raw": True,
        "min_sec": 25,
        "max_sec": 60,
        "max_cuts": 5,
        "scout_per_query": 5,
        "scout_min_sec": DEFAULT_MIN_DURATION_SEC,
        "scout_max_sec": DEFAULT_MAX_DURATION_SEC,
        "scout_allow_unknown": True,
        "last_candidates": [],
    }

    latest_tx = _list_transcripts(temp_dir)
    if latest_tx:
        state["transcript_path"] = latest_tx[-1]
    latest_cuts = _list_cuts_files(temp_dir)
    if latest_cuts:
        state["cuts_path"] = latest_cuts[-1]

    while True:
        tx_name = Path(state["transcript_path"]).name if state["transcript_path"] else "nenhum"
        cuts_name = Path(state["cuts_path"]).name if state["cuts_path"] else "nenhum"
        mp4_files = sorted(output_dir.glob("*.mp4"))
        cand_count = len(state["last_candidates"])

        print("\n" + "=" * 68)
        print("RADAR COGNITIVO (@radarcognitivo.evolution_lab) — MODO INTERATIVO")
        print("=" * 68)
        print(f"  URL ativa    : {state['url'] or '(não definida)'}")
        print(f"  Candidatos   : {cand_count} em memória")
        print(f"  Transcrição  : {tx_name}")
        print(f"  Curadoria    : {cuts_name}")
        print(f"  Modelo Gemini: {state['model']}")
        print(
            f"  Limpar bruto : {'sim' if state['cleanup_raw'] else 'não'} "
            f"| Cortes: {state['max_cuts']} ({state['min_sec']}-{state['max_sec']}s)"
        )
        print(f"  Saída output/: {len(mp4_files)} arquivo(s) .mp4 | {get_resource_snapshot()}")
        print("-" * 68)
        print("  [1] Discovery / Scout — descobrir episódios candidatos")
        print("  [2] Definir / colar URL manualmente")
        print("  [3] Etapa 1 — Baixar áudio e transcrever (ou escolher cache em temp/)")
        print("  [4] Etapa 2 — Curadoria editorial (gerar ou inspecionar *_cuts.json)")
        print("  [5] Etapa 3 — Renderizar Shorts 9:16 em output/ (sem publicar)")
        print("  [6] Etapa 4 — Publicação seletiva (src/publish_select.py)")
        print("  [7] Configurações da sessão (modelo, scout, limpeza do bruto, nº cortes)")
        print("  [0] Sair")
        print("-" * 68)

        op = input("Opção: ").strip()

        try:
            if op == "0":
                print("[Menu] Encerrando modo interativo.")
                return

            elif op == "1":
                if state["last_candidates"]:
                    modo = input(
                        "[n] Novo Discovery via Scout / [l] Listar candidatos atuais / [Enter] Novo Scout: "
                    ).strip().lower()
                else:
                    modo = "n"

                if modo == "l" and state["last_candidates"]:
                    candidates = state["last_candidates"]
                else:
                    candidates = discover_topics(
                        per_query=state["scout_per_query"],
                        min_duration_sec=state["scout_min_sec"],
                        max_duration_sec=state["scout_max_sec"],
                        allow_unknown_duration=state["scout_allow_unknown"],
                        temp_dir=temp_dir,
                    )
                    state["last_candidates"] = candidates

                if not candidates:
                    print("[Discovery] Nenhum candidato inédito encontrado.")
                    continue

                _print_candidates(candidates)
                sel = input(
                    f"Escolha o número para usar como URL ativa [1-{len(candidates)}] (Enter mantém): "
                ).strip()
                if sel.isdigit() and 1 <= int(sel) <= len(candidates):
                    chosen = candidates[int(sel) - 1]
                    state["url"] = chosen["url"]
                    print(f"[Discovery] URL ativa definida: {state['url']}")

            elif op == "2":
                nova_url = input(f"URL do YouTube [{state['url']}]: ").strip()
                if nova_url:
                    state["url"] = nova_url
                    print(f"[Menu] URL ativa: {state['url']}")

            elif op == "3":
                use_cache = input("Usar *_transcript.json já existente em temp/? [s/N]: ").strip().lower()
                if use_cache == "s":
                    chosen_tx = _pick_file(_list_transcripts(temp_dir), "transcrição")
                    if chosen_tx:
                        state["transcript_path"] = chosen_tx
                        print(f"[Menu] Transcrição ativa: {chosen_tx}")
                else:
                    url = state["url"] or input("Informe a URL do episódio: ").strip()
                    if not url:
                        print("[Menu] URL obrigatória para baixar e transcrever.")
                        continue
                    state["url"] = url
                    media = download_episode(url, temp_dir, audio_only=True)
                    tx_res = transcribe_media(media["file_path"], temp_dir)
                    tx_path = _resolve_transcript_path(tx_res, media["file_path"], temp_dir)
                    state["transcript_path"] = tx_path
                    print(f"[Menu] Transcrição concluída: {tx_path}")

            elif op == "4":
                tx_path = state["transcript_path"] or _pick_file(_list_transcripts(temp_dir), "transcrição")
                if not tx_path:
                    print("[Menu] Nenhuma transcrição disponível.")
                    continue
                tx_path = Path(tx_path)
                state["transcript_path"] = tx_path
                tx_data = _load_transcript(tx_path)

                stem = Path(str(tx_data["source_file"])).stem
                expected_cuts = temp_dir / f"{stem}_cuts.json"

                if expected_cuts.exists():
                    action = input(
                        f"Cache {expected_cuts.name} encontrado. [v] Visualizar / [r] Regerar via Gemini / [Enter] Usar: "
                    ).strip().lower()
                    if action == "v":
                        state["cuts_path"] = expected_cuts
                        _preview_cuts(expected_cuts)
                        continue
                    overwrite = action == "r"
                else:
                    overwrite = True

                cuts = curate_cuts(
                    transcript_data=tx_data,
                    output_dir=temp_dir,
                    min_sec=state["min_sec"],
                    max_sec=state["max_sec"],
                    max_cuts=state["max_cuts"],
                    model_name=state["model"],
                    topic_focus=DEFAULT_TOPIC_FOCUS,
                    overwrite=overwrite,
                )
                state["cuts_path"] = expected_cuts
                _preview_cuts(expected_cuts)
                print(f"[Menu] {len(cuts)} corte(s) pronto(s) em {expected_cuts}")

            elif op == "5":
                tx_path = state["transcript_path"] or _pick_file(_list_transcripts(temp_dir), "transcrição")
                cuts_path = state["cuts_path"] or _pick_file(_list_cuts_files(temp_dir), "cortes")
                if not tx_path or not cuts_path:
                    print("[Menu] Selecione uma transcrição e um *_cuts.json antes de renderizar.")
                    continue

                tx_path = Path(tx_path)
                cuts_path = Path(cuts_path)
                state["transcript_path"] = tx_path
                state["cuts_path"] = cuts_path

                tx_data = _load_transcript(tx_path)
                cuts = json.loads(cuts_path.read_text(encoding="utf-8"))
                stem = Path(str(tx_data["source_file"])).stem
                video_file = temp_dir / f"{stem}.mp4"

                if not video_file.exists():
                    url = state["url"] or input(
                        f"Vídeo bruto {video_file.name} ausente em temp/. Cole a URL para baixar: "
                    ).strip()
                    if not url:
                        print("[Menu] URL obrigatória para baixar o vídeo bruto.")
                        continue
                    state["url"] = url
                    video_media = download_episode(url, temp_dir, audio_only=False)
                    video_file = Path(video_media["file_path"])

                rendered = render_cuts(
                    video_path=str(video_file),
                    transcript_data=tx_data,
                    cuts=cuts,
                    output_dir=output_dir,
                    temp_dir=temp_dir,
                )
                print(f"[Menu] Renderizados {len(rendered)} vídeo(s) em {output_dir}/")

                if state["cleanup_raw"] and video_file.exists():
                    video_file.unlink()
                    print(f"[Menu] Vídeo bruto removido de temp/: {video_file.name}")

            elif op == "6":
                nl = input("Publicar como não listado (unlisted)? [s/N]: ").strip().lower() == "s"
                cmd = [sys.executable, "src/publish_select.py"]
                if nl:
                    cmd.extend(["--privacy", "unlisted"])
                repo_root = Path(__file__).resolve().parents[1]
                subprocess.run(cmd, cwd=str(repo_root), check=False)

            elif op == "7":
                novo_modelo = input(f"Modelo Gemini [{state['model']}]: ").strip()
                if novo_modelo:
                    state["model"] = novo_modelo

                per_q = input(f"Candidatos por query no Scout [{state['scout_per_query']}]: ").strip()
                if per_q.isdigit() and int(per_q) > 0:
                    state["scout_per_query"] = int(per_q)

                limpar = input(
                    f"Remover .mp4 bruto após renderizar? [{'s' if state['cleanup_raw'] else 'n'}]: "
                ).strip().lower()
                if limpar in {"s", "n"}:
                    state["cleanup_raw"] = limpar == "s"

                max_c = input(f"Máximo de cortes por episódio [{state['max_cuts']}]: ").strip()
                if max_c.isdigit() and int(max_c) > 0:
                    state["max_cuts"] = int(max_c)

                print("[Menu] Configurações atualizadas.")

            else:
                print("[Menu] Opção inválida.")

        except Exception as exc:
            print(f"[Menu][ERRO] {type(exc).__name__}: {exc}", flush=True)


if __name__ == "__main__":
    run_interactive_menu()