#!/bin/bash
# agent/stress_test.sh
# Generates CPU, memory, and network anomalies for demo purposes.

echo "=== Stress Test: Generating Anomalies ==="
echo ""

echo "[1/3] CPU spike (30 seconds, 4 workers)..."
stress-ng --cpu 4 --timeout 30s --quiet &
CPU_PID=$!

sleep 5

echo "[2/3] Memory pressure (25 seconds, 2 workers, 256MB each)..."
stress-ng --vm 2 --vm-bytes 256M --timeout 25s --quiet &
MEM_PID=$!

sleep 5

echo "[3/3] Network activity (generating traffic)..."
for i in $(seq 1 50); do
    dd if=/dev/urandom bs=64K count=16 2>/dev/null | cat > /dev/null
done &
NET_PID=$!

echo ""
echo "Waiting for stress tests to complete..."
wait $CPU_PID $MEM_PID $NET_PID 2>/dev/null

echo ""
echo "=== Stress Test Complete ==="
echo "Check the server console for anomaly alerts."
