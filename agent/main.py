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
