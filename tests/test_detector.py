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

    for _ in range(10):
        sample = rng.normal(loc=[50, 50, 50, 50], scale=2).tolist()
        result = detector.score("cpu_mem", sample)

    assert result["status"] == "ok" or result["status"] == "anomaly"
    assert "score" in result


def test_detector_flags_anomaly():
    """An extreme outlier should be flagged as anomaly after training."""
    detector = AnomalyDetector(warmup_samples=20, contamination=0.05)
    rng = np.random.RandomState(42)

    for _ in range(20):
        sample = rng.normal(loc=[50, 50, 50, 50], scale=1).tolist()
        detector.score("cpu_mem", sample)

    outlier = [999, 999, 999, 999]
    result = detector.score("cpu_mem", outlier)
    assert result["status"] == "anomaly"


def test_detector_multiple_categories():
    """Each category has its own independent model."""
    detector = AnomalyDetector(warmup_samples=5)
    rng = np.random.RandomState(42)

    for _ in range(5):
        detector.score("cpu_mem", rng.normal(loc=[50, 50, 50, 50], scale=1).tolist())

    net_result = detector.score("network", [100, 200, 0, 0])
    assert net_result["status"] == "warmup"
