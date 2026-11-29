import os
import time
from contextlib import contextmanager
from typing import Iterator


def format_duration(seconds: float) -> str:
    total_sec = max(0, int(round(seconds)))
    mins, secs = divmod(total_sec, 60)
    hours, mins = divmod(mins, 60)
    if hours > 0:
        return f"{hours}h {mins:02d}m {secs:02d}s"
    return f"{mins:02d}m {secs:02d}s"


def _read_proc_rss_mb() -> float:
    """Retorna o consumo de RAM (RSS) do processo Python atual em MB."""
    try:
        with open("/proc/self/status", "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    kb = int(line.split()[1])
                    return kb / 1024.0
    except OSError:
        pass
    return 0.0


def _read_system_mem_mb() -> tuple[float, float]:
    """Retorna (mem_disponivel_mb, mem_total_mb) no Linux/WSL."""
    mem_total_kb = 0
    mem_avail_kb = 0
    try:
        with open("/proc/meminfo", "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    mem_total_kb = int(line.split()[1])
                elif line.startswith("MemAvailable:"):
                    mem_avail_kb = int(line.split()[1])
    except OSError:
        pass
    return mem_avail_kb / 1024.0, mem_total_kb / 1024.0


def get_resource_snapshot() -> str:
    """Gera um resumo curto de RAM do processo, RAM livre no WSL e carga de CPU."""
    proc_rss = _read_proc_rss_mb()
    avail_mb, total_mb = _read_system_mem_mb()
    try:
        load_1m, _, _ = os.getloadavg()
        cpu_info = f"Load1m={load_1m:.2f}"
    except OSError:
        cpu_info = "Load1m=N/A"

    if total_mb > 0:
        mem_info = f"RAM Proc={proc_rss:.0f}MB | WSL Livre={avail_mb:.0f}/{total_mb:.0f}MB"
    else:
        mem_info = f"RAM Proc={proc_rss:.0f}MB"

    return f"{mem_info} | {cpu_info}"


@contextmanager
def track_step(step_name: str, extra_info: str = "") -> Iterator[dict[str, float]]:
    """Context manager que exibe início, recursos e duração total de uma etapa."""
    detail = f" ({extra_info})" if extra_info else ""
    start_ts = time.perf_counter()
    print(f"[{step_name}] Iniciando{detail}... | {get_resource_snapshot()}", flush=True)

    stats: dict[str, float] = {"elapsed_sec": 0.0}
    try:
        yield stats
    except Exception as exc:
        elapsed = time.perf_counter() - start_ts
        stats["elapsed_sec"] = elapsed
        print(
            f"[{step_name}] ERRO após {format_duration(elapsed)}: {exc} | {get_resource_snapshot()}",
            flush=True,
        )
        raise
    else:
        elapsed = time.perf_counter() - start_ts
        stats["elapsed_sec"] = elapsed
        print(
            f"[{step_name}] Concluído em {format_duration(elapsed)} | {get_resource_snapshot()}",
            flush=True,
        )