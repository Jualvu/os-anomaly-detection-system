# Monitor Inteligente de Sistema
Proyecto Final Sistemas Operativos 2
integrantes: JulioAndres Alvarado Viquez / Luis Arturo Diaz Uceda
Link doc: https://docs.google.com/document/d/1SEKe5GawA86Z7qmqkD6P7tn4CWQXeHNEyWpvvkvn99I/edit?usp=sharing
Anomaly detection system that monitors OS metrics using machine learning.

## Architecture

- **Agent**: Reads system metrics from `/proc` (CPU, memory, processes, network)
  and sends them over a raw TCP socket to the server.
- **Server**: Receives metrics, runs Isolation Forest models to detect anomalies,
  and outputs color-coded alerts to console + log file.

## Quick Start

```bash
# Build and start both containers
docker-compose up --build

# In another terminal, trigger anomalies for demo
docker exec -it proyecto-agent-1 bash /app/stress_test.sh

# Check anomaly log
cat logs/anomaly.log
```

## How It Works

1. Agent collects metrics from `/proc` every 5 seconds
2. Metrics are sent as length-prefixed JSON over TCP to the server
3. Server collects ~100 baseline samples (~8 minutes warm-up)
4. After training, each new sample is scored by three Isolation Forest models
5. Anomalies are printed in red to console and logged to `logs/anomaly.log`

## Running Tests

```bash
pip install scikit-learn numpy
python -m pytest tests/ -v
```
