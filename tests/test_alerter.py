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
