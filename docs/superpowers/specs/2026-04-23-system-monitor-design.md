# Monitor Inteligente de Sistema - Design Spec

**Date:** 2026-04-23
**Status:** Draft

## Context

University project for "Procesos de Software" course. The goal is to build an intelligent system monitor that collects OS metrics, uses machine learning to detect anomalies, and alerts automatically. The project must demonstrate: reading from `/proc`, client-server networking, and remote monitoring.

## Decisions

- **Language:** Python
- **Environment:** Docker containers (Linux, for `/proc` access)
- **Networking:** Raw TCP sockets (length-prefixed JSON)
- **Alerting:** Console (color-coded) + log file
- **ML:** scikit-learn Isolation Forest
- **Anomaly scope:** CPU/memory spikes, suspicious processes, network anomalies

## Architecture

Two-process client-server running in separate Docker containers via `docker-compose`:

```
┌─────────────────────┐         TCP Socket        ┌─────────────────────────┐
│   AGENT CONTAINER   │  ───── JSON metrics ────>  │    SERVER CONTAINER     │
│                     │        (port 9999)         │                         │
│  /proc reader       │                            │  Socket listener        │
│  Metric collector   │                            │  Anomaly detector (IF)  │
│  TCP client         │                            │  Alert manager          │
│                     │                            │  Log writer             │
└─────────────────────┘                            └─────────────────────────┘
```

The agent reads system metrics from `/proc` every 5 seconds, packages them as JSON, and sends them over a persistent TCP connection. The server receives metrics, runs three Isolation Forest models (one per category), and outputs alerts.

## Component Design

### 1. Metric Collection (Agent)

Reads directly from `/proc` files (no psutil):

| Category | Source | Data Points |
|----------|--------|-------------|
| CPU | `/proc/stat` | Per-CPU usage %, idle %, system %, user % |
| Memory | `/proc/meminfo` | Total, available, used %, swap used % |
| Processes | `/proc/<pid>/stat`, `/proc/<pid>/status` | Top 10 by CPU/mem, count, zombie count |
| Network | `/proc/net/dev` | Bytes in/out per interface, packets, error rates |

**Collection loop:**
- Configurable interval (default: 5 seconds)
- Each cycle produces one JSON payload with all metrics + timestamp
- CPU usage requires two reads of `/proc/stat` with a delta to calculate percentages

**JSON payload:**
```json
{
  "timestamp": "2026-04-23T10:30:00Z",
  "hostname": "agent-01",
  "cpu": {"user": 12.5, "system": 3.2, "idle": 84.3},
  "memory": {"total_mb": 8192, "used_pct": 67.2, "swap_pct": 1.0},
  "processes": {"count": 142, "zombies": 0, "top_cpu": [{"pid": 1234, "name": "python", "cpu_pct": 45.2}]},
  "network": {"eth0": {"rx_bytes": 1024000, "tx_bytes": 512000, "rx_errors": 0, "tx_errors": 0}}
}
```

### 2. TCP Socket Protocol

Length-prefixed JSON over a persistent TCP connection:

```
[4 bytes: message length (big-endian uint32)][JSON payload bytes]
```

- Agent connects to `server:9999` on startup
- Reconnects with exponential backoff (1s, 2s, 4s... max 30s) on disconnect
- Server spawns a thread per connected agent
- No encryption (internal Docker network)

### 3. Anomaly Detection (Server)

Three independent Isolation Forest models:

1. **CPU/Memory detector** -- Features: `[cpu_user, cpu_system, mem_used_pct, swap_pct]`
2. **Process detector** -- Features: `[process_count, zombie_count, top_process_cpu_pct, top_process_mem_pct]`
3. **Network detector** -- Features: `[rx_bytes_delta, tx_bytes_delta, rx_errors, tx_errors]` (deltas between consecutive readings)

**Training strategy:**
- **Warm-up:** Collect first ~100 snapshots (~8 min at 5s intervals) as baseline
- **Initial fit:** Train models on the baseline
- **Scoring:** Each new snapshot is scored; scores below threshold trigger alerts
- **Retrain:** Every 500 samples, retrain to adapt to gradual drift

**Isolation Forest config:**
- `contamination=0.05`
- `n_estimators=100`
- `random_state=42`

### 4. Alerting

**Console output:** ANSI color-coded:
- Red: anomaly detected
- Yellow: warm-up phase / warnings
- Green: periodic normal status

**Log file:** `anomaly.log` with structured entries:
```
[2026-04-23 10:35:22] ANOMALY [CPU/MEM] agent-01: cpu_user=95.2%, mem=89.1% (score: -0.32)
```

Log file mounted as a Docker volume for persistence.

## Project Structure

```
proyecto/
├── docker-compose.yml
├── agent/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── main.py              # Entry point, collection loop
│   ├── proc_reader.py       # Reads /proc files, parses metrics
│   └── tcp_client.py        # Socket connection, send logic
├── server/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── main.py              # Entry point, starts socket server
│   ├── tcp_server.py        # Socket listener, message parsing
│   ├── detector.py          # Isolation Forest models, scoring
│   └── alerter.py           # Console + log output
├── shared/
│   └── config.py            # Shared constants (port, interval, thresholds)
│                             # Copied into both containers at build time
└── README.md
```

**Dependencies:**
- Agent: none (pure stdlib -- socket, json, os, struct, time)
- Server: `scikit-learn`, `numpy`

## Testing & Demo

**Stress test script:** `stress_test.sh` in the agent container using `stress-ng` to generate:
- CPU spikes: `stress-ng --cpu 4 --timeout 30s`
- Memory pressure: `stress-ng --vm 2 --vm-bytes 256M --timeout 30s`
- Network activity: `dd if=/dev/zero bs=1M count=100 | nc -u localhost 12345` (or similar)

**Demo flow:**
1. `docker-compose up` -- starts agent + server
2. Watch normal baseline collection (green output, ~8 min warm-up)
3. Run `stress_test.sh` in agent container
4. Watch red anomaly alerts appear in server console
5. Check `anomaly.log` for structured history

**Unit tests:** Test `proc_reader.py` parsing with mock `/proc` file contents (string fixtures).

## Docker Compose

```yaml
services:
  server:
    build: ./server
    ports:
      - "9999:9999"
    volumes:
      - ./logs:/app/logs
  agent:
    build: ./agent
    depends_on:
      - server
    privileged: true  # needed for full /proc access
```
