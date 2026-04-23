import pytest
from agent.proc_reader import parse_proc_stat, calculate_cpu_percent, parse_proc_net_dev, parse_proc_processes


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
    assert abs(total - 100.0) < 1.0


from agent.proc_reader import parse_proc_meminfo, parse_proc_net_dev, parse_proc_processes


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
    assert result["used_pct"] == pytest.approx(44.9, abs=1)
    assert result["swap_pct"] == pytest.approx(9.4, abs=1)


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
    assert "lo" not in result


def test_parse_proc_processes(tmp_path):
    """Test process parsing using a mock /proc directory structure."""
    pid1 = tmp_path / "1"
    pid1.mkdir()
    (pid1 / "stat").write_text(
        "1 (systemd) S 0 1 1 0 -1 4194560 "
        "100 200 0 0 500 100 0 0 20 0 1 0 1 10000000 2000 18446744073709551615"
    )
    (pid1 / "status").write_text(
        "Name:\tsystemd\nState:\tS (sleeping)\nVmRSS:\t10240 kB\n"
    )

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


from unittest.mock import patch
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

    read_calls = {
        "/proc/stat": iter([stat_content_1, stat_content_2]),
        "/proc/meminfo": iter([meminfo_content]),
        "/proc/net/dev": iter([net_dev_content]),
    }

    def mock_read(path):
        if path in read_calls:
            return next(read_calls[path])
        raise FileNotFoundError(path)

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
