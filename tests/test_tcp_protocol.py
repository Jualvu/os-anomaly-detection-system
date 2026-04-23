# tests/test_tcp_protocol.py
import json
import struct
import socket
import threading
import time
from agent.tcp_client import encode_message, MetricsClient
from server.tcp_server import decode_message, MetricsServer


def test_encode_message():
    payload = {"cpu": {"user": 10.5}}
    encoded = encode_message(payload)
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
    half = data[: len(data) // 2]
    decoded, remainder = decode_message(half)
    assert decoded is None
    assert remainder == half


def test_client_server_round_trip():
    """Test that client can send a message and server receives it."""
    received = []

    def on_metrics(data):
        received.append(data)

    # Create server with port 0 (OS picks a free port)
    server = MetricsServer("127.0.0.1", 0, on_metrics)
    server.server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.server_sock.bind(("127.0.0.1", 0))
    server.server_sock.listen(5)
    port = server.server_sock.getsockname()[1]
    server.running = True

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

    client = MetricsClient("127.0.0.1", port)
    client.connect()
    client.send({"test": "hello"})
    time.sleep(0.5)

    assert len(received) == 1
    assert received[0] == {"test": "hello"}

    client.close()
    server.stop()
