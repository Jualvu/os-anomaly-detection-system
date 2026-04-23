# server/detector.py
"""Anomaly detection using Isolation Forest per metric category."""

import numpy as np
from sklearn.ensemble import IsolationForest
import logging

logger = logging.getLogger(__name__)


class AnomalyDetector:
    """Manages per-category Isolation Forest models with warm-up training."""

    def __init__(
        self,
        warmup_samples: int = 100,
        retrain_interval: int = 500,
        contamination: float = 0.05,
        n_estimators: int = 100,
        random_state: int = 42,
    ):
        self.warmup_samples = warmup_samples
        self.retrain_interval = retrain_interval
        self.contamination = contamination
        self.n_estimators = n_estimators
        self.random_state = random_state

        self.buffers = {}
        self.models = {}
        self.sample_counts = {}

    def score(self, category: str, features: list) -> dict:
        """Score a single sample for a given category.
        Returns dict with status ("warmup", "ok", or "anomaly"), score, samples_collected.
        """
        if category not in self.buffers:
            self.buffers[category] = []
            self.sample_counts[category] = 0

        self.buffers[category].append(features)
        self.sample_counts[category] += 1

        if category not in self.models:
            if len(self.buffers[category]) < self.warmup_samples:
                return {
                    "status": "warmup",
                    "samples_collected": len(self.buffers[category]),
                }
            self._train(category)

        if self.sample_counts[category] >= self.retrain_interval:
            self._train(category)
            self.sample_counts[category] = 0

        model = self.models[category]
        sample_array = np.array(features).reshape(1, -1)
        raw_score = model.decision_function(sample_array)[0]
        prediction = model.predict(sample_array)[0]

        status = "anomaly" if prediction == -1 else "ok"

        return {
            "status": status,
            "score": round(float(raw_score), 4),
        }

    def _train(self, category: str):
        """Train (or retrain) the Isolation Forest for a category."""
        data = np.array(self.buffers[category])
        model = IsolationForest(
            contamination=self.contamination,
            n_estimators=self.n_estimators,
            random_state=self.random_state,
        )
        model.fit(data)
        self.models[category] = model
        logger.info(f"Trained {category} model on {len(data)} samples")
