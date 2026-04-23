# Intelligent System Monitor - Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a two-container system that collects OS metrics from `/proc`, sends them over raw TCP sockets, and uses Isolation Forest to detect anomalies in real time.

**Architecture:** Agent container reads `/proc` files every 5 seconds and sends JSON metrics over a length-prefixed TCP socket to a server container. The server runs three Isolation Forest models (CPU/mem, processes, network) and outputs color-coded alerts to console + log file. Containers are orchestrated with docker-compose.

**Tech Stack:** Python 3.11, scikit-learn, numpy, Docker, docker-compose

---

## File Map

```
proyecto/
├── docker-compose.yml                 # Orchestrates agent + server containers
├── shared/
│   └── config.py                      # Shared constants (port, interval, thresholds)
├── agent/
│   ├── Dockerfile                     # Python 3.11-slim + stress-ng
│   ├── requirements.txt               # Empty (stdlib only)
│   ├── main.py                        # Entry point: collection loop
│   ├── proc_reader.py                 # Reads and parses /proc files
│   ├── tcp_client.py                  # TCP socket client with reconnect
│   └── stress_test.sh                 # Demo script to generate anomalies
├── server/
│   ├── Dockerfile                     # Python 3.11-slim + scikit-learn
│   ├── requirements.txt               # scikit-learn, numpy
│   ├── main.py                        # Entry point: starts TCP server
│   ├── tcp_server.py                  # TCP socket listener, message parsing
│   ├── detector.py                    # Isolation Forest models + scoring
│   └── alerter.py                     # Console + log file output
└── tests/
    ├── test_proc_reader.py            # Unit tests for /proc parsing
    ├── test_tcp_protocol.py           # Unit tests for send/recv protocol
    ├── test_detector.py               # Unit tests for anomaly detection
    └── test_alerter.py                # Unit tests for alert formatting
```

---

### Task 1: Shared Config

**Files:**
- Create: `shared/config.py`

- [ ] **Step 1: Create the shared config module**

```python
# shared/config.py
"""Shared configuration constants for agent and server."""

# Networking
SERVER_HOST = "server"
SERVER_PORT = 9999

# Metric collection
COLLECTION_INTERVAL = 5  # seconds
CPU_SAMPLE_INTERVAL = 1  # seconds between /proc/stat reads for CPU delta

# Anomaly detection
WARMUP_SAMPLES = 100
RETRAIN_INTERVAL = 500
CONTAMINATION = 0.05
N_ESTIMATORS = 100
RANDOM_STATE = 42

# Alerting
LOG_FILE = "/app/logs/anomaly.log"
```

- [ ] **Step 2: Commit**

```bash
git add shared/config.py
git commit -m "feat: add shared config module with constants"
```

---

### Task 2: /proc Reader — CPU and Memory

**Files:**
- Create: `agent/proc_reader.py`
- Create: `tests/test_proc_reader.py`

- [ ] **Step 1: Write failing tests for CPU parsing**

```python
# tests/test_proc_reader.py
import pytest
from agent.proc_reader import parse_proc_stat, calculate_cpu_percent


PROC_STAT_SAMPLE_1 = """\
cpu  10132153 290696 3084719 46828483 16683 0 25195 0 0 0
cpu0 5066076 145348 1542359 23414241 8341 0 12597 0 0 0
"""

PROC_STAT_SAMPLE_2 = """\
cpu  10132253 290696 3084819 46828583 16683 0 25195 0 0 0
cpu0 5066126 145348 1542409 23414291 8341 0 12597 0 0 0
"""


def test_parse_proc_stat():
    result = parse_proc_stat(PROC_STAT_SAMPLE_1)
    assert "user" in result
    assert "system" in result
    assert "idle" in result
    assert result["user"] == 10132153
    assert result["system"] == 3084719
    assert result["idle"] == 46828483


def test_calculate_cpu_percent():
    prev = parse_proc_stat(PROC_STAT_SAMPLE_1)
    curr = parse_proc_stat(PROC_STAT_SAMPLE_2)
    pct = calculate_cpu_percent(prev, curr)
    assert 0 <= pct["user"] <= 100
    assert 0 <= pct["system"] <= 100
    assert 0 <= pct["idle"] <= 100
    total = pct["user"] + pct["system"] + pct["idle"]
    assert abs(total - 100.0) < 1.0  # should sum to ~100
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd /Users/jualvu/workspace/ulatina_projects/cuatri_11/procesos_software/proyecto && python -m pytest tests/test_proc_reader.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'agent.proc_reader'`

- [ ] **Step 3: Write failing tests for memory parsing**

Add to `tests/test_proc_reader.py`:

```python
from agent.proc_reader import parse_proc_meminfo


PROC_MEMINFO_SAMPLE = """\
MemTotal:        8167948 kB
MemFree:         1024000 kB
MemAvailable:    4500000 kB
Buffers:          300000 kB
Cached:          2000000 kB
SwapTotal:       2097148 kB
SwapFree:        1900000 kB
"""


def test_parse_proc_meminfo():
    result = parse_proc_meminfo(PROC_MEMINFO_SAMPLE)
    assert result["total_mb"] == pytest.approx(7976.5, abs=1)
    assert 0 <= result["used_pct"] <= 100
    assert 0 <= result["swap_pct"] <= 100
    # MemAvailable = 4500000 kB, MemTotal = 8167948 kB
    # used_pct = (1 - 4500000/8167948) * 100 ≈ 44.9%
    assert result["used_pct"] == pytest.approx(44.9, abs=1)
    # SwapUsed = 2097148 - 1900000 = 197148, swap_pct = 197148/2097148 * 100 ≈ 9.4%
    assert result["swap_pct"] == pytest.approx(9.4, abs=1)
```

- [ ] **Step 4: Implement CPU and memory readers**

```python
# agent/proc_reader.py
"""Read and parse Linux /proc files for system metrics."""

import os
import time
import socket
from datetime import datetime, timezone


def parse_proc_stat(content: str) -> dict:
    """Parse /proc/stat content and return raw CPU jiffies.

    Returns dict with keys: user, nice, system, idle, iowait, irq, softirq, steal
    """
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
    """Parse /proc/meminfo content and return memory usage.

    Returns dict with keys: total_mb, used_pct, swap_pct
    """
    values = {}
    for line in content.strip().splitlines():
        parts = line.split()
        key = parts[0].rstrip(":")
        values[key] = int(parts[1])  # value in kB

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
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `python -m pytest tests/test_proc_reader.py -v`
Expected: All 3 tests PASS

- [ ] **Step 6: Commit**

```bash
git add agent/proc_reader.py tests/test_proc_reader.py
git commit -m "feat: add /proc readers for CPU and memory"
```

---

### Task 3: /proc Reader — Network and Processes

**Files:**
- Modify: `agent/proc_reader.py`
- Modify: `tests/test_proc_reader.py`

- [ ] **Step 1: Write failing tests for network parsing**

Add to `tests/test_proc_reader.py`:

```python
from agent.proc_reader import parse_proc_net_dev


PROC_NET_DEV_SAMPLE = """\
Inter-|   Receive                                                |  Transmit
 face |bytes    packets errs drop fifo frame compressed multicast|bytes    packets errs drop fifo colls carrier compressed
    lo:  162338      636    0    0    0     0          0         0   162338      636    0    0    0     0       0          0
  eth0: 1024000     7654    2    0    0     0          0         0   512000     5432    1    0    0     0       0          0
"""


def test_parse_proc_net_dev():
    result = parse_proc_net_dev(PROC_NET_DEV_SAMPLE)
    assert "eth0" in result
    assert result["eth0"]["rx_bytes"] == 1024000
    assert result["eth0"]["tx_bytes"] == 512000
    assert result["eth0"]["rx_errors"] == 2
    assert result["eth0"]["tx_errors"] == 1
    # lo should be excluded
    assert "lo" not in result
```

- [ ] **Step 2: Write failing tests for process parsing**

Add to `tests/test_proc_reader.py`:

```python
from agent.proc_reader import parse_proc_processes


def test_parse_proc_processes(tmp_path):
    """Test process parsing using a mock /proc directory structure."""
    # Create mock /proc/1/stat
    pid1 = tmp_path / "1"
    pid1.mkdir()
    # Fields: pid (comm) state ppid pgrp session tty_nr tpgid flags
    # minflt cminflt majflt cmajflt utime stime ...
    (pid1 / "stat").write_text(
        "1 (systemd) S 0 1 1 0 -1 4194560 "
        "100 200 0 0 500 100 0 0 20 0 1 0 1 10000000 2000 18446744073709551615"
    )
    (pid1 / "status").write_text(
        "Name:\tsystemd\nState:\tS (sleeping)\nVmRSS:\t10240 kB\n"
    )

    # Create mock /proc/2/stat (zombie)
    pid2 = tmp_path / "2"
    pid2.mkdir()
    (pid2 / "stat").write_text(
        "2 (defunct) Z 1 2 1 0 -1 0 "
        "0 0 0 0 0 0 0 0 20 0 1 0 2 0 0 18446744073709551615"
    )
    (pid2 / "status").write_text("Name:\tdefunct\nState:\tZ (zombie)\nVmRSS:\t0 kB\n")

    result = parse_proc_processes(str(tmp_path))
    assert result["count"] == 2
    assert result["zombies"] == 1
    assert len(result["top_cpu"]) >= 1
    assert result["top_cpu"][0]["name"] == "systemd"
    assert result["top_cpu"][0]["pid"] == 1
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `python -m pytest tests/test_proc_reader.py::test_parse_proc_net_dev tests/test_proc_reader.py::test_parse_proc_processes -v`
Expected: FAIL — `ImportError`

- [ ] **Step 4: Implement network and process readers**

Add to `agent/proc_reader.py`:

```python
def parse_proc_net_dev(content: str) -> dict:
    """Parse /proc/net/dev content and return per-interface network stats.

    Returns dict keyed by interface name (excluding 'lo'), each with:
    rx_bytes, tx_bytes, rx_errors, tx_errors
    """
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
    """Scan /proc/<pid>/ directories and return process summary.

    Returns dict with: count, zombies, top_cpu (list of top 10 by CPU time)
    """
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

        # Parse stat: find comm (in parens), then fields after
        comm_start = stat_content.index("(")
        comm_end = stat_content.rindex(")")
        name = stat_content[comm_start + 1 : comm_end]
        fields_after_comm = stat_content[comm_end + 2 :].split()
        state = fields_after_comm[0]

        if state == "Z":
            zombie_count += 1

        # utime is field index 11 after comm, stime is 12
        utime = int(fields_after_comm[11])
        stime = int(fields_after_comm[12])
        cpu_time = utime + stime

        # Parse VmRSS from status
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

    # Sort by CPU time descending, take top 10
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
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `python -m pytest tests/test_proc_reader.py -v`
Expected: All 5 tests PASS

- [ ] **Step 6: Commit**

```bash
git add agent/proc_reader.py tests/test_proc_reader.py
git commit -m "feat: add /proc readers for network and processes"
```

---

### Task 4: /proc Reader — Collect All Metrics

**Files:**
- Modify: `agent/proc_reader.py`
- Modify: `tests/test_proc_reader.py`

- [ ] **Step 1: Write failing test for the combined collector**

Add to `tests/test_proc_reader.py`:

```python
from unittest.mock import patch, mock_open
from agent.proc_reader import collect_metrics


def test_collect_metrics(tmp_path):
    """Test the full metric collection pipeline."""
    stat_content_1 = "cpu  100 0 50 800 10 0 5 0 0 0\n"
    stat_content_2 = "cpu  200 0 80 850 10 0 5 0 0 0\n"
    meminfo_content = (
        "MemTotal:        8167948 kB\n"
        "MemFree:         1024000 kB\n"
        "MemAvailable:    4500000 kB\n"
        "SwapTotal:       2097148 kB\n"
        "SwapFree:        1900000 kB\n"
    )
    net_dev_content = (
        "Inter-|   Receive                                                |  Transmit\n"
        " face |bytes    packets errs drop fifo frame compressed multicast|bytes    packets errs drop fifo colls carrier compressed\n"
        "  eth0: 1024000 7654 0 0 0 0 0 0 512000 5432 0 0 0 0 0 0\n"
    )

    # Create mock /proc structure for processes
    pid1 = tmp_path / "1"
    pid1.mkdir()
    (pid1 / "stat").write_text(
        "1 (init) S 0 1 1 0 -1 0 0 0 0 0 100 50 0 0 20 0 1 0 1 10000000 2000 18446744073709551615"
    )
    (pid1 / "status").write_text("Name:\tinit\nState:\tS\nVmRSS:\t5120 kB\n")

    def mock_read(path):
        reads = {
            "/proc/stat": [stat_content_1, stat_content_2],
            "/proc/meminfo": [meminfo_content],
            "/proc/net/dev": [net_dev_content],
        }
        if path in reads:
            return reads[path].pop(0)
        raise FileNotFoundError(path)

    read_call_map = {}

    def side_effect_read(path):
        if path not in read_call_map:
            read_call_map[path] = mock_read(path)
        else:
            read_call_map[path] = mock_read(path)
        return read_call_map[path]

    with patch("agent.proc_reader._read_file", side_effect=mock_read):
        with patch("agent.proc_reader.PROC_PATH", str(tmp_path)):
            with patch("agent.proc_reader.CPU_SAMPLE_INTERVAL", 0):
                result = collect_metrics()

    assert "timestamp" in result
    assert "hostname" in result
    assert "cpu" in result
    assert "memory" in result
    assert "processes" in result
    assert "network" in result
    assert result["cpu"]["user"] >= 0
    assert result["memory"]["total_mb"] > 0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_proc_reader.py::test_collect_metrics -v`
Expected: FAIL — `ImportError`

- [ ] **Step 3: Implement collect_metrics**

Add to the top of `agent/proc_reader.py` (after existing imports):

```python
PROC_PATH = "/proc"
CPU_SAMPLE_INTERVAL = 1  # imported from config at runtime


def _read_file(path: str) -> str:
    """Read a file and return its contents."""
    with open(path) as f:
        return f.read()


def collect_metrics() -> dict:
    """Collect all system metrics from /proc. Returns a single JSON-ready dict."""
    # CPU: read twice with a delay to calculate delta
    stat1 = parse_proc_stat(_read_file("/proc/stat"))
    time.sleep(CPU_SAMPLE_INTERVAL)
    stat2 = parse_proc_stat(_read_file("/proc/stat"))
    cpu = calculate_cpu_percent(stat1, stat2)

    # Memory
    memory = parse_proc_meminfo(_read_file("/proc/meminfo"))

    # Processes
    processes = parse_proc_processes(PROC_PATH)

    # Network
    network = parse_proc_net_dev(_read_file("/proc/net/dev"))

    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "hostname": socket.gethostname(),
        "cpu": cpu,
        "memory": memory,
        "processes": processes,
        "network": network,
    }
```

- [ ] **Step 4: Run all proc_reader tests**

Run: `python -m pytest tests/test_proc_reader.py -v`
Expected: All 6 tests PASS

- [ ] **Step 5: Commit**

```bash
git add agent/proc_reader.py tests/test_proc_reader.py
git commit -m "feat: add collect_metrics combining all /proc readers"
```

---

### Task 5: TCP Protocol — Send and Receive

**Files:**
- Create: `agent/tcp_client.py`
- Create: `server/tcp_server.py`
- Create: `tests/test_tcp_protocol.py`

- [ ] **Step 1: Write failing tests for protocol encoding/decoding**

```python
# tests/test_tcp_protocol.py
import json
import struct
import socket
import threading
import time
from agent.tcp_client import encode_message
from server.tcp_server import decode_message


def test_encode_message():
    payload = {"cpu": {"user": 10.5}}
    encoded = encode_message(payload)
    # First 4 bytes are length prefix
    length = struct.unpack("!I", encoded[:4])[0]
    body = encoded[4:]
    assert length == len(body)
    assert json.loads(body) == payload


def test_decode_message():
    payload = {"cpu": {"user": 10.5}}
    body = json.dumps(payload).encode("utf-8")
    data = struct.pack("!I", len(body)) + body
    decoded, remainder = decode_message(data)
    assert decoded == payload
    assert remainder == b""


def test_decode_partial_message():
    payload = {"test": True}
    body = json.dumps(payload).encode("utf-8")
    data = struct.pack("!I", len(body)) + body
    # Send only half the data
    half = data[: len(data) // 2]
    decoded, remainder = decode_message(half)
    assert decoded is None
    assert remainder == half
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_tcp_protocol.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implement encode_message in tcp_client.py**

```python
# agent/tcp_client.py
"""TCP client for sending metrics to the anomaly detection server."""

import json
import socket
import struct
import time
import logging

logger = logging.getLogger(__name__)


def encode_message(payload: dict) -> bytes:
    """Encode a dict as a length-prefixed JSON message.

    Format: [4 bytes big-endian uint32 length][JSON bytes]
    """
    body = json.dumps(payload).encode("utf-8")
    return struct.pack("!I", len(body)) + body


class MetricsClient:
    """TCP client that sends metric payloads to the server with auto-reconnect."""

    def __init__(self, host: str, port: int):
        self.host = host
        self.port = port
        self.sock = None

    def connect(self):
        """Connect to the server with exponential backoff."""
        delay = 1
        max_delay = 30
        while True:
            try:
                self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                self.sock.connect((self.host, self.port))
                logger.info(f"Connected to {self.host}:{self.port}")
                return
            except ConnectionRefusedError:
                logger.warning(f"Connection refused, retrying in {delay}s...")
                time.sleep(delay)
                delay = min(delay * 2, max_delay)

    def send(self, payload: dict):
        """Send a metric payload. Reconnects on failure."""
        if self.sock is None:
            self.connect()
        try:
            self.sock.sendall(encode_message(payload))
        except (BrokenPipeError, ConnectionResetError, OSError):
            logger.warning("Connection lost, reconnecting...")
            self.sock = None
            self.connect()
            self.sock.sendall(encode_message(payload))

    def close(self):
        """Close the connection."""
        if self.sock:
            self.sock.close()
            self.sock = None
```

- [ ] **Step 4: Implement decode_message in tcp_server.py**

```python
# server/tcp_server.py
"""TCP server that receives metric payloads from agents."""

import json
import socket
import struct
import threading
import logging

logger = logging.getLogger(__name__)


def decode_message(data: bytes) -> tuple:
    """Decode a length-prefixed JSON message from a byte buffer.

    Returns (parsed_dict, remaining_bytes) or (None, data) if incomplete.
    """
    if len(data) < 4:
        return None, data

    length = struct.unpack("!I", data[:4])[0]
    if len(data) < 4 + length:
        return None, data

    body = data[4 : 4 + length]
    remainder = data[4 + length :]
    return json.loads(body), remainder


class MetricsServer:
    """TCP server that accepts agent connections and processes metrics."""

    def __init__(self, host: str, port: int, on_metrics):
        self.host = host
        self.port = port
        self.on_metrics = on_metrics
        self.running = False

    def start(self):
        """Start listening for agent connections."""
        self.running = True
        self.server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server_sock.bind((self.host, self.port))
        self.server_sock.listen(5)
        logger.info(f"Server listening on {self.host}:{self.port}")

        while self.running:
            try:
                self.server_sock.settimeout(1.0)
                client_sock, addr = self.server_sock.accept()
                logger.info(f"Agent connected from {addr}")
                thread = threading.Thread(
                    target=self._handle_client,
                    args=(client_sock, addr),
                    daemon=True,
                )
                thread.start()
            except socket.timeout:
                continue

    def _handle_client(self, client_sock: socket.socket, addr):
        """Handle a single agent connection, reading messages in a loop."""
        buffer = b""
        try:
            while self.running:
                data = client_sock.recv(65536)
                if not data:
                    logger.info(f"Agent {addr} disconnected")
                    break
                buffer += data
                while True:
                    message, buffer = decode_message(buffer)
                    if message is None:
                        break
                    self.on_metrics(message)
        except (ConnectionResetError, OSError) as e:
            logger.warning(f"Agent {addr} connection error: {e}")
        finally:
            client_sock.close()

    def stop(self):
        """Stop the server."""
        self.running = False
        self.server_sock.close()
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `python -m pytest tests/test_tcp_protocol.py -v`
Expected: All 3 tests PASS

- [ ] **Step 6: Write integration test for client-server round-trip**

Add to `tests/test_tcp_protocol.py`:

```python
def test_client_server_round_trip():
    """Test that client can send a message and server receives it."""
    received = []

    def on_metrics(data):
        received.append(data)

    server = MetricsServer("127.0.0.1", 0, on_metrics)  # port 0 = OS picks
    server.server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.server_sock.bind(("127.0.0.1", 0))
    server.server_sock.listen(5)
    port = server.server_sock.getsockname()[1]
    server.running = True

    server_thread = threading.Thread(target=server.start, daemon=True)
    # Override start to skip bind (already done)
    def accept_loop():
        while server.running:
            try:
                server.server_sock.settimeout(1.0)
                client_sock, addr = server.server_sock.accept()
                threading.Thread(
                    target=server._handle_client,
                    args=(client_sock, addr),
                    daemon=True,
                ).start()
            except socket.timeout:
                continue

    server_thread = threading.Thread(target=accept_loop, daemon=True)
    server_thread.start()

    from agent.tcp_client import MetricsClient

    client = MetricsClient("127.0.0.1", port)
    client.connect()
    client.send({"test": "hello"})
    time.sleep(0.5)

    assert len(received) == 1
    assert received[0] == {"test": "hello"}

    client.close()
    server.stop()
```

- [ ] **Step 7: Run all protocol tests**

Run: `python -m pytest tests/test_tcp_protocol.py -v`
Expected: All 4 tests PASS

- [ ] **Step 8: Commit**

```bash
git add agent/tcp_client.py server/tcp_server.py tests/test_tcp_protocol.py
git commit -m "feat: add TCP client and server with length-prefixed protocol"
```

---

### Task 6: Anomaly Detector

**Files:**
- Create: `server/detector.py`
- Create: `tests/test_detector.py`

- [ ] **Step 1: Write failing tests for the detector**

```python
# tests/test_detector.py
import numpy as np
from server.detector import AnomalyDetector


def test_detector_warmup():
    """Detector should report warmup until enough samples collected."""
    detector = AnomalyDetector(warmup_samples=5)
    sample = [1.0, 2.0, 3.0, 4.0]
    result = detector.score("cpu_mem", sample)
    assert result["status"] == "warmup"
    assert result["samples_collected"] == 1


def test_detector_trains_after_warmup():
    """After enough samples, detector should train and start scoring."""
    detector = AnomalyDetector(warmup_samples=10)
    rng = np.random.RandomState(42)

    # Feed 10 normal samples
    for _ in range(10):
        sample = rng.normal(loc=[50, 50, 50, 50], scale=2).tolist()
        result = detector.score("cpu_mem", sample)

    # 10th sample should trigger training and return a score
    assert result["status"] == "ok" or result["status"] == "anomaly"
    assert "score" in result


def test_detector_flags_anomaly():
    """An extreme outlier should be flagged as anomaly after training."""
    detector = AnomalyDetector(warmup_samples=20, contamination=0.05)
    rng = np.random.RandomState(42)

    # Feed 20 very stable normal samples
    for _ in range(20):
        sample = rng.normal(loc=[50, 50, 50, 50], scale=1).tolist()
        detector.score("cpu_mem", sample)

    # Now send an extreme outlier
    outlier = [999, 999, 999, 999]
    result = detector.score("cpu_mem", outlier)
    assert result["status"] == "anomaly"


def test_detector_multiple_categories():
    """Each category has its own independent model."""
    detector = AnomalyDetector(warmup_samples=5)
    rng = np.random.RandomState(42)

    # Train cpu_mem
    for _ in range(5):
        detector.score("cpu_mem", rng.normal(loc=[50, 50, 50, 50], scale=1).tolist())

    # network should still be in warmup
    net_result = detector.score("network", [100, 200, 0, 0])
    assert net_result["status"] == "warmup"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_detector.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implement the anomaly detector**

```python
# server/detector.py
"""Anomaly detection using Isolation Forest per metric category."""

import numpy as np
from sklearn.ensemble import IsolationForest
import logging

logger = logging.getLogger(__name__)


class AnomalyDetector:
    """Manages per-category Isolation Forest models with warm-up training."""

    def __init__(
        self,
        warmup_samples: int = 100,
        retrain_interval: int = 500,
        contamination: float = 0.05,
        n_estimators: int = 100,
        random_state: int = 42,
    ):
        self.warmup_samples = warmup_samples
        self.retrain_interval = retrain_interval
        self.contamination = contamination
        self.n_estimators = n_estimators
        self.random_state = random_state

        # Per-category state
        self.buffers = {}       # category -> list of samples
        self.models = {}        # category -> trained IsolationForest
        self.sample_counts = {} # category -> total samples seen since last train

    def score(self, category: str, features: list) -> dict:
        """Score a single sample for a given category.

        Returns dict with:
          - status: "warmup", "ok", or "anomaly"
          - score: float (only when status != "warmup")
          - samples_collected: int (only during warmup)
        """
        if category not in self.buffers:
            self.buffers[category] = []
            self.sample_counts[category] = 0

        self.buffers[category].append(features)
        self.sample_counts[category] += 1

        # Still warming up
        if category not in self.models:
            if len(self.buffers[category]) < self.warmup_samples:
                return {
                    "status": "warmup",
                    "samples_collected": len(self.buffers[category]),
                }
            # Enough samples — train
            self._train(category)

        # Check if retrain is needed
        if self.sample_counts[category] >= self.retrain_interval:
            self._train(category)
            self.sample_counts[category] = 0

        # Score the sample
        model = self.models[category]
        sample_array = np.array(features).reshape(1, -1)
        raw_score = model.decision_function(sample_array)[0]
        prediction = model.predict(sample_array)[0]

        status = "anomaly" if prediction == -1 else "ok"

        return {
            "status": status,
            "score": round(float(raw_score), 4),
        }

    def _train(self, category: str):
        """Train (or retrain) the Isolation Forest for a category."""
        data = np.array(self.buffers[category])
        model = IsolationForest(
            contamination=self.contamination,
            n_estimators=self.n_estimators,
            random_state=self.random_state,
        )
        model.fit(data)
        self.models[category] = model
        logger.info(
            f"Trained {category} model on {len(data)} samples"
        )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_detector.py -v`
Expected: All 4 tests PASS

- [ ] **Step 5: Commit**

```bash
git add server/detector.py tests/test_detector.py
git commit -m "feat: add Isolation Forest anomaly detector with per-category models"
```

---

### Task 7: Alerter

**Files:**
- Create: `server/alerter.py`
- Create: `tests/test_alerter.py`

- [ ] **Step 1: Write failing tests for alert formatting**

```python
# tests/test_alerter.py
import os
from server.alerter import format_alert, Alerter


def test_format_alert_anomaly():
    result = format_alert(
        category="CPU/MEM",
        hostname="agent-01",
        details="cpu_user=95.2%, mem=89.1%",
        score=-0.32,
        status="anomaly",
    )
    assert "ANOMALY" in result
    assert "CPU/MEM" in result
    assert "agent-01" in result
    assert "-0.32" in result


def test_format_alert_ok():
    result = format_alert(
        category="CPU/MEM",
        hostname="agent-01",
        details="cpu_user=12.0%, mem=45.0%",
        score=0.15,
        status="ok",
    )
    assert "OK" in result
    assert "CPU/MEM" in result


def test_format_alert_warmup():
    result = format_alert(
        category="CPU/MEM",
        hostname="agent-01",
        details="collecting baseline",
        score=None,
        status="warmup",
    )
    assert "WARMUP" in result


def test_alerter_writes_log(tmp_path):
    log_file = str(tmp_path / "test.log")
    alerter = Alerter(log_file=log_file)
    alerter.alert(
        category="NET",
        hostname="agent-01",
        details="rx_bytes=999999",
        score=-0.5,
        status="anomaly",
    )
    assert os.path.exists(log_file)
    with open(log_file) as f:
        content = f.read()
    assert "ANOMALY" in content
    assert "NET" in content
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_alerter.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implement the alerter**

```python
# server/alerter.py
"""Alert output: color-coded console + log file."""

import os
from datetime import datetime

# ANSI color codes
RED = "\033[91m"
YELLOW = "\033[93m"
GREEN = "\033[92m"
RESET = "\033[0m"
BOLD = "\033[1m"


def format_alert(
    category: str,
    hostname: str,
    details: str,
    score: float | None,
    status: str,
) -> str:
    """Format an alert message (no ANSI codes — plain text for logging)."""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    tag = status.upper()
    score_str = f" (score: {score})" if score is not None else ""
    return f"[{timestamp}] {tag} [{category}] {hostname}: {details}{score_str}"


class Alerter:
    """Outputs alerts to console (color-coded) and log file."""

    def __init__(self, log_file: str):
        self.log_file = log_file
        # Ensure log directory exists
        os.makedirs(os.path.dirname(log_file), exist_ok=True)

    def alert(
        self,
        category: str,
        hostname: str,
        details: str,
        score: float | None,
        status: str,
    ):
        """Output an alert to console and log file."""
        plain = format_alert(category, hostname, details, score, status)

        # Console output with color
        if status == "anomaly":
            color = RED + BOLD
        elif status == "warmup":
            color = YELLOW
        else:
            color = GREEN

        print(f"{color}{plain}{RESET}")

        # Log file (anomalies and warmup only — skip routine OK messages)
        if status in ("anomaly", "warmup"):
            with open(self.log_file, "a") as f:
                f.write(plain + "\n")
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_alerter.py -v`
Expected: All 4 tests PASS

- [ ] **Step 5: Commit**

```bash
git add server/alerter.py tests/test_alerter.py
git commit -m "feat: add alerter with color-coded console and log output"
```

---

### Task 8: Agent Entry Point

**Files:**
- Create: `agent/main.py`

- [ ] **Step 1: Implement the agent main loop**

```python
# agent/main.py
"""Agent entry point: collect metrics and send to server."""

import sys
import os
import time
import logging

# Add parent dir to path so shared config is importable
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from shared.config import SERVER_HOST, SERVER_PORT, COLLECTION_INTERVAL
from proc_reader import collect_metrics
from tcp_client import MetricsClient

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [AGENT] %(levelname)s: %(message)s",
)
logger = logging.getLogger(__name__)


def main():
    logger.info(f"Starting agent, sending to {SERVER_HOST}:{SERVER_PORT}")
    logger.info(f"Collection interval: {COLLECTION_INTERVAL}s")

    client = MetricsClient(SERVER_HOST, SERVER_PORT)
    client.connect()

    try:
        while True:
            try:
                metrics = collect_metrics()
                client.send(metrics)
                logger.info(
                    f"Sent metrics: CPU user={metrics['cpu']['user']}%, "
                    f"MEM={metrics['memory']['used_pct']}%"
                )
            except Exception as e:
                logger.error(f"Error collecting/sending metrics: {e}")
            time.sleep(COLLECTION_INTERVAL)
    except KeyboardInterrupt:
        logger.info("Agent shutting down")
    finally:
        client.close()


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Commit**

```bash
git add agent/main.py
git commit -m "feat: add agent entry point with collection loop"
```

---

### Task 9: Server Entry Point

**Files:**
- Create: `server/main.py`

- [ ] **Step 1: Implement the server main with metric processing pipeline**

```python
# server/main.py
"""Server entry point: receive metrics and detect anomalies."""

import sys
import os
import logging

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from shared.config import (
    SERVER_PORT,
    WARMUP_SAMPLES,
    RETRAIN_INTERVAL,
    CONTAMINATION,
    N_ESTIMATORS,
    RANDOM_STATE,
    LOG_FILE,
)
from tcp_server import MetricsServer
from detector import AnomalyDetector
from alerter import Alerter

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [SERVER] %(levelname)s: %(message)s",
)
logger = logging.getLogger(__name__)


def create_metrics_handler(detector: AnomalyDetector, alerter: Alerter):
    """Create a callback that processes incoming metric payloads."""
    prev_network = {}

    def handle_metrics(payload: dict):
        nonlocal prev_network
        hostname = payload.get("hostname", "unknown")

        # --- CPU/Memory ---
        cpu = payload["cpu"]
        mem = payload["memory"]
        cpu_mem_features = [cpu["user"], cpu["system"], mem["used_pct"], mem["swap_pct"]]
        cpu_mem_result = detector.score("cpu_mem", cpu_mem_features)

        details = f"cpu_user={cpu['user']}%, cpu_sys={cpu['system']}%, mem={mem['used_pct']}%, swap={mem['swap_pct']}%"
        alerter.alert(
            category="CPU/MEM",
            hostname=hostname,
            details=details,
            score=cpu_mem_result.get("score"),
            status=cpu_mem_result["status"],
        )

        # --- Processes ---
        procs = payload["processes"]
        top_cpu_pct = procs["top_cpu"][0]["cpu_pct"] if procs["top_cpu"] else 0
        # Get top memory process — we use cpu_pct field which stores cpu_time
        top_mem_pct = procs["top_cpu"][0]["cpu_pct"] if procs["top_cpu"] else 0
        proc_features = [procs["count"], procs["zombies"], top_cpu_pct, top_mem_pct]
        proc_result = detector.score("processes", proc_features)

        details = f"count={procs['count']}, zombies={procs['zombies']}, top_cpu={top_cpu_pct}"
        alerter.alert(
            category="PROC",
            hostname=hostname,
            details=details,
            score=proc_result.get("score"),
            status=proc_result["status"],
        )

        # --- Network ---
        network = payload["network"]
        for iface, stats in network.items():
            prev = prev_network.get(iface, stats)
            rx_delta = stats["rx_bytes"] - prev["rx_bytes"]
            tx_delta = stats["tx_bytes"] - prev["tx_bytes"]
            net_features = [
                max(rx_delta, 0),
                max(tx_delta, 0),
                stats.get("rx_errors", 0),
                stats.get("tx_errors", 0),
            ]
            net_result = detector.score("network", net_features)

            details = f"iface={iface}, rx_delta={rx_delta}, tx_delta={tx_delta}, rx_err={stats.get('rx_errors', 0)}"
            alerter.alert(
                category="NET",
                hostname=hostname,
                details=details,
                score=net_result.get("score"),
                status=net_result["status"],
            )
            prev_network[iface] = stats

    return handle_metrics


def main():
    logger.info(f"Starting server on port {SERVER_PORT}")
    logger.info(f"Warm-up: {WARMUP_SAMPLES} samples, retrain every {RETRAIN_INTERVAL}")

    detector = AnomalyDetector(
        warmup_samples=WARMUP_SAMPLES,
        retrain_interval=RETRAIN_INTERVAL,
        contamination=CONTAMINATION,
        n_estimators=N_ESTIMATORS,
        random_state=RANDOM_STATE,
    )
    alerter = Alerter(log_file=LOG_FILE)
    handler = create_metrics_handler(detector, alerter)

    server = MetricsServer("0.0.0.0", SERVER_PORT, handler)
    try:
        server.start()
    except KeyboardInterrupt:
        logger.info("Server shutting down")
    finally:
        server.stop()


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Commit**

```bash
git add server/main.py
git commit -m "feat: add server entry point with metric processing pipeline"
```

---

### Task 10: Docker Setup

**Files:**
- Create: `agent/Dockerfile`
- Create: `agent/requirements.txt`
- Create: `server/Dockerfile`
- Create: `server/requirements.txt`
- Create: `docker-compose.yml`

- [ ] **Step 1: Create agent Dockerfile**

```dockerfile
# agent/Dockerfile
FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    stress-ng \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
COPY ../shared/config.py /app/shared/config.py

CMD ["python", "main.py"]
```

Note: The `COPY ../shared/` won't work from Dockerfile context. We handle this via docker-compose build context instead. Revised:

```dockerfile
# agent/Dockerfile
FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    stress-ng \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY agent/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY shared/ /app/shared/
COPY agent/ /app/

CMD ["python", "main.py"]
```

- [ ] **Step 2: Create agent requirements.txt**

```
# agent/requirements.txt
# No dependencies — agent uses stdlib only
```

- [ ] **Step 3: Create server Dockerfile**

```dockerfile
# server/Dockerfile
FROM python:3.11-slim

WORKDIR /app

COPY server/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY shared/ /app/shared/
COPY server/ /app/

RUN mkdir -p /app/logs

CMD ["python", "main.py"]
```

- [ ] **Step 4: Create server requirements.txt**

```
# server/requirements.txt
scikit-learn==1.6.1
numpy==2.2.4
```

- [ ] **Step 5: Create docker-compose.yml**

```yaml
# docker-compose.yml
services:
  server:
    build:
      context: .
      dockerfile: server/Dockerfile
    ports:
      - "9999:9999"
    volumes:
      - ./logs:/app/logs

  agent:
    build:
      context: .
      dockerfile: agent/Dockerfile
    depends_on:
      - server
    privileged: true
```

- [ ] **Step 6: Commit**

```bash
git add agent/Dockerfile agent/requirements.txt server/Dockerfile server/requirements.txt docker-compose.yml
git commit -m "feat: add Docker and docker-compose configuration"
```

---

### Task 11: Stress Test Script

**Files:**
- Create: `agent/stress_test.sh`

- [ ] **Step 1: Create the stress test script**

```bash
#!/bin/bash
# agent/stress_test.sh
# Generates CPU, memory, and network anomalies for demo purposes.

echo "=== Stress Test: Generating Anomalies ==="
echo ""

echo "[1/3] CPU spike (30 seconds, 4 workers)..."
stress-ng --cpu 4 --timeout 30s --quiet &
CPU_PID=$!

sleep 5

echo "[2/3] Memory pressure (25 seconds, 2 workers, 256MB each)..."
stress-ng --vm 2 --vm-bytes 256M --timeout 25s --quiet &
MEM_PID=$!

sleep 5

echo "[3/3] Network activity (generating traffic)..."
for i in $(seq 1 50); do
    dd if=/dev/urandom bs=64K count=16 2>/dev/null | cat > /dev/null
done &
NET_PID=$!

echo ""
echo "Waiting for stress tests to complete..."
wait $CPU_PID $MEM_PID $NET_PID 2>/dev/null

echo ""
echo "=== Stress Test Complete ==="
echo "Check the server console for anomaly alerts."
```

- [ ] **Step 2: Make it executable**

```bash
chmod +x agent/stress_test.sh
```

- [ ] **Step 3: Commit**

```bash
git add agent/stress_test.sh
git commit -m "feat: add stress test script for anomaly demo"
```

---

### Task 12: Create `__init__.py` files and README

**Files:**
- Create: `agent/__init__.py`
- Create: `server/__init__.py`
- Create: `shared/__init__.py`
- Create: `tests/__init__.py`
- Create: `README.md`

- [ ] **Step 1: Create empty `__init__.py` files for test imports**

```bash
touch agent/__init__.py server/__init__.py shared/__init__.py tests/__init__.py
```

- [ ] **Step 2: Create README.md**

```markdown
# Monitor Inteligente de Sistema

Anomaly detection system that monitors OS metrics using machine learning.

## Architecture

- **Agent**: Reads system metrics from `/proc` (CPU, memory, processes, network)
  and sends them over a raw TCP socket to the server.
- **Server**: Receives metrics, runs Isolation Forest models to detect anomalies,
  and outputs color-coded alerts to console + log file.

## Quick Start

```bash
# Build and start both containers
docker-compose up --build

# In another terminal, trigger anomalies for demo
docker exec -it proyecto-agent-1 bash /app/stress_test.sh

# Check anomaly log
cat logs/anomaly.log
```

## How It Works

1. Agent collects metrics from `/proc` every 5 seconds
2. Metrics are sent as length-prefixed JSON over TCP to the server
3. Server collects ~100 baseline samples (~8 minutes warm-up)
4. After training, each new sample is scored by three Isolation Forest models
5. Anomalies are printed in red to console and logged to `logs/anomaly.log`

## Running Tests

```bash
pip install scikit-learn numpy
python -m pytest tests/ -v
```
```

- [ ] **Step 3: Commit**

```bash
git add agent/__init__.py server/__init__.py shared/__init__.py tests/__init__.py README.md
git commit -m "feat: add init files and README"
```

---

### Task 13: End-to-End Verification

- [ ] **Step 1: Run all unit tests locally**

```bash
pip install scikit-learn numpy
python -m pytest tests/ -v
```

Expected: All tests pass.

- [ ] **Step 2: Build and start containers**

```bash
docker-compose up --build
```

Expected: Server starts and shows "Server listening on 0.0.0.0:9999". Agent connects and starts sending metrics. Server shows yellow "WARMUP" messages.

- [ ] **Step 3: Wait for warm-up to complete**

Wait ~8 minutes (100 samples at 5s intervals). Server should show green "OK" messages after training.

- [ ] **Step 4: Run stress test**

In a separate terminal:

```bash
docker exec -it proyecto-agent-1 bash /app/stress_test.sh
```

Expected: Server shows red "ANOMALY" alerts for CPU/MEM and potentially NET categories.

- [ ] **Step 5: Verify log file**

```bash
cat logs/anomaly.log
```

Expected: Contains structured ANOMALY entries with timestamps, categories, and scores.

- [ ] **Step 6: Final commit (if any fixes were needed)**

```bash
git add -A
git commit -m "fix: adjustments from end-to-end testing"
```
