"""Shared configuration constants for agent and server."""

# Networking
SERVER_HOST = "server"
SERVER_PORT = 9999

# Metric collection
COLLECTION_INTERVAL = 5  # seconds
CPU_SAMPLE_INTERVAL = 1  # seconds between /proc/stat reads for CPU delta

# Anomaly detection
WARMUP_SAMPLES = 100
RETRAIN_INTERVAL = 500
CONTAMINATION = 0.05
N_ESTIMATORS = 100
RANDOM_STATE = 42

# Alerting
LOG_FILE = "/app/logs/anomaly.log"
