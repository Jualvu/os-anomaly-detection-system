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
        self.server_sock = None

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
        if self.server_sock:
            self.server_sock.close()
