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
    assert abs(total - 100.0) < 1.0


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
    assert result["used_pct"] == pytest.approx(44.9, abs=1)
    assert result["swap_pct"] == pytest.approx(9.4, abs=1)
