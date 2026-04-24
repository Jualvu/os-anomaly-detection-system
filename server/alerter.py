"""Alert output: color-coded console + log file."""

import os
from datetime import datetime

# ANSI color codes
RED = "\033[91m"
YELLOW = "\033[93m"
GREEN = "\033[92m"
RESET = "\033[0m"
BOLD = "\033[1m"


def format_alert(
    category: str,
    hostname: str,
    details: str,
    score: float | None,
    status: str,
) -> str:
    """Format an alert message (no ANSI codes — plain text for logging)."""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    tag = status.upper()
    score_str = f" (score: {score})" if score is not None else ""
    return f"[{timestamp}] {tag} [{category}] {hostname}: {details}{score_str}"


class Alerter:
    """Outputs alerts to console (color-coded) and log file."""

    def __init__(self, log_file: str):
        self.log_file = log_file
        # Ensure log directory exists
        os.makedirs(os.path.dirname(log_file), exist_ok=True)

    def alert(
        self,
        category: str,
        hostname: str,
        details: str,
        score: float | None,
        status: str,
    ):
        """Output an alert to console and log file."""
        plain = format_alert(category, hostname, details, score, status)

        # Console output with color
        if status == "anomaly":
            color = RED + BOLD
        elif status == "warmup":
            color = YELLOW
        else:
            color = GREEN

        print(f"{color}{plain}{RESET}")

        # Log file (anomalies and warmup only — skip routine OK messages)
        if status in ("anomaly", "warmup"):
            with open(self.log_file, "a") as f:
                f.write(plain + "\n")
