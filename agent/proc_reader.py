"""Read and parse Linux /proc files for system metrics."""

import os
import time
import socket
from datetime import datetime, timezone


def parse_proc_stat(content: str) -> dict:
    """Parse /proc/stat content and return raw CPU jiffies."""
    for line in content.strip().splitlines():
        if line.startswith("cpu "):
            parts = line.split()
            return {
                "user": int(parts[1]),
                "nice": int(parts[2]),
                "system": int(parts[3]),
                "idle": int(parts[4]),
                "iowait": int(parts[5]),
                "irq": int(parts[6]),
                "softirq": int(parts[7]),
                "steal": int(parts[8]),
            }
    raise ValueError("No aggregate cpu line found in /proc/stat")


def calculate_cpu_percent(prev: dict, curr: dict) -> dict:
    """Calculate CPU usage percentages from two /proc/stat snapshots."""
    prev_idle = prev["idle"] + prev["iowait"]
    curr_idle = curr["idle"] + curr["iowait"]

    prev_total = sum(prev.values())
    curr_total = sum(curr.values())

    total_delta = curr_total - prev_total
    idle_delta = curr_idle - prev_idle

    if total_delta == 0:
        return {"user": 0.0, "system": 0.0, "idle": 100.0}

    user_delta = (curr["user"] + curr["nice"]) - (prev["user"] + prev["nice"])
    system_delta = (curr["system"] + curr["irq"] + curr["softirq"]) - (
        prev["system"] + prev["irq"] + prev["softirq"]
    )

    return {
        "user": round(user_delta / total_delta * 100, 1),
        "system": round(system_delta / total_delta * 100, 1),
        "idle": round(idle_delta / total_delta * 100, 1),
    }


def parse_proc_meminfo(content: str) -> dict:
    """Parse /proc/meminfo content and return memory usage."""
    values = {}
    for line in content.strip().splitlines():
        parts = line.split()
        key = parts[0].rstrip(":")
        values[key] = int(parts[1])

    total = values["MemTotal"]
    available = values["MemAvailable"]
    swap_total = values.get("SwapTotal", 0)
    swap_free = values.get("SwapFree", 0)

    used_pct = (1 - available / total) * 100 if total > 0 else 0
    swap_pct = ((swap_total - swap_free) / swap_total * 100) if swap_total > 0 else 0

    return {
        "total_mb": round(total / 1024, 1),
        "used_pct": round(used_pct, 1),
        "swap_pct": round(swap_pct, 1),
    }
