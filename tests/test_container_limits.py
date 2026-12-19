"""CIS Docker Benchmark limits in the compose file: processes, CPU, memory, log size, and the
existing lock-down (read-only, no capabilities, no new privileges)."""
from pathlib import Path

COMPOSE = (Path(__file__).resolve().parent.parent / "compose.yaml").read_text()


def test_limits():
    for line in ("pids_limit: 200", 'cpus: "1.0"', "mem_limit: 512m", "driver: json-file", 'max-size: "10m"', 'max-file: "3"'):
        assert f"    {line}" in COMPOSE or f"        {line}" in COMPOSE or f"      {line}" in COMPOSE, line


def test_lock_down_stays():
    for line in ("read_only: true", "cap_drop: [ALL]", 'security_opt: ["no-new-privileges:true"]'):
        assert line in COMPOSE, line
