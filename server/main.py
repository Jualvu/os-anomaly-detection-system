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
