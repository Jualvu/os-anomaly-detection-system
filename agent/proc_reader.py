"""Read and parse Linux /proc files for system metrics."""

import os
import time
import socket
from datetime import datetime, timezone

PROC_PATH = "/proc"
CPU_SAMPLE_INTERVAL = 1


def _read_file(path: str) -> str:
    """Read a file and return its contents."""
    with open(path) as f:
        return f.read()


def collect_metrics() -> dict:
    """Collect all system metrics from /proc. Returns a single JSON-ready dict."""
    stat1 = parse_proc_stat(_read_file("/proc/stat"))
    time.sleep(CPU_SAMPLE_INTERVAL)
    stat2 = parse_proc_stat(_read_file("/proc/stat"))
    cpu = calculate_cpu_percent(stat1, stat2)

    memory = parse_proc_meminfo(_read_file("/proc/meminfo"))
    processes = parse_proc_processes(PROC_PATH)
    network = parse_proc_net_dev(_read_file("/proc/net/dev"))

    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "hostname": socket.gethostname(),
        "cpu": cpu,
        "memory": memory,
        "processes": processes,
        "network": network,
    }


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


def parse_proc_net_dev(content: str) -> dict:
    """Parse /proc/net/dev content and return per-interface network stats.
    Returns dict keyed by interface name (excluding 'lo')."""
    result = {}
    for line in content.strip().splitlines():
        if ":" not in line or line.strip().startswith("Inter") or line.strip().startswith("face"):
            continue
        iface, data = line.split(":", 1)
        iface = iface.strip()
        if iface == "lo":
            continue
        parts = data.split()
        result[iface] = {
            "rx_bytes": int(parts[0]),
            "rx_packets": int(parts[1]),
            "rx_errors": int(parts[2]),
            "tx_bytes": int(parts[8]),
            "tx_packets": int(parts[9]),
            "tx_errors": int(parts[10]),
        }
    return result


def parse_proc_processes(proc_path: str = "/proc") -> dict:
    """Scan /proc/<pid>/ directories and return process summary."""
    processes = []
    zombie_count = 0
    total_count = 0

    for entry in os.listdir(proc_path):
        if not entry.isdigit():
            continue

        pid = int(entry)
        stat_path = os.path.join(proc_path, entry, "stat")
        status_path = os.path.join(proc_path, entry, "status")

        try:
            with open(stat_path) as f:
                stat_content = f.read()
            with open(status_path) as f:
                status_content = f.read()
        except (FileNotFoundError, PermissionError):
            continue

        total_count += 1

        comm_start = stat_content.index("(")
        comm_end = stat_content.rindex(")")
        name = stat_content[comm_start + 1 : comm_end]
        fields_after_comm = stat_content[comm_end + 2 :].split()
        state = fields_after_comm[0]

        if state == "Z":
            zombie_count += 1

        utime = int(fields_after_comm[11])
        stime = int(fields_after_comm[12])
        cpu_time = utime + stime

        mem_kb = 0
        for line in status_content.splitlines():
            if line.startswith("VmRSS:"):
                mem_kb = int(line.split()[1])
                break

        processes.append({
            "pid": pid,
            "name": name,
            "cpu_time": cpu_time,
            "mem_kb": mem_kb,
        })

    processes.sort(key=lambda p: p["cpu_time"], reverse=True)
    top_cpu = [
        {"pid": p["pid"], "name": p["name"], "cpu_pct": p["cpu_time"]}
        for p in processes[:10]
    ]

    return {
        "count": total_count,
        "zombies": zombie_count,
        "top_cpu": top_cpu,
    }
