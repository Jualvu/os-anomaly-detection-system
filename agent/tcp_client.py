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
