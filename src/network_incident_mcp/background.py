"""Routine "noise": everyday alarms and log lines that are not part of any fault.

They make the data look like a real network, so an agent has to filter out
irrelevant events instead of seeing only fault evidence. Everything here is
generated from templates with a seeded random number generator, so it is the
same on every run.
"""

from datetime import datetime, timedelta

from network_incident_mcp.config import SIMULATED_NOW, to_iso
from network_incident_mcp.models import Alarm, Device, LogLine
from network_incident_mcp.stable_random import StableRandom

BACKGROUND_ALARM_COUNT = 25  # random, all cleared
BACKGROUND_LOG_COUNT = 300

ALL_TYPES = ("router", "switch", "firewall")

# (severity, alarm_type, message, device types it can appear on)
ALARM_TEMPLATES = [
    ("minor", "HIGH_CPU", "CPU utilization at {high_pct}% for 5 minutes", ALL_TYPES),
    ("warning", "FAN_SPEED", "Fan tray 1 running above normal speed", ("router", "switch")),
    ("warning", "TEMPERATURE", "Inlet temperature {temp}C above warning threshold 40C", ALL_TYPES),
    ("warning", "AUTH_FAILURE", "{count} failed SSH logins from 192.0.2.{host}", ALL_TYPES),
    (
        "minor",
        "INTERFACE_ERRORS",
        "Output drops on uplink: {count} in 5 minutes",
        ("router", "switch"),
    ),
    ("warning", "NTP_UNSYNC", "NTP server 192.0.2.5 unreachable; clock drift {ms} ms", ALL_TYPES),
    ("minor", "MEMORY_HIGH", "Memory utilization at {high_pct}%", ALL_TYPES),
    ("warning", "SNMP_TIMEOUT", "{count} consecutive SNMP poll timeouts", ALL_TYPES),
]

# Two long-running warnings that are still active but have nothing to do with the faults.
FIXED_ACTIVE_ALARMS = [
    Alarm(
        "fw-hq-01",
        "warning",
        "CERT_EXPIRY",
        "VPN certificate expires in 21 days",
        "2026-03-08T00:00:00Z",
    ),
    Alarm(
        "sw-hq-core-01",
        "warning",
        "FAN_SPEED",
        "Fan tray 2 running above normal speed",
        "2026-03-09T16:20:00Z",
    ),
]

# (level, facility, message, device types it can appear on)
LOG_TEMPLATES = [
    ("info", "AUTH", "User netops-sim logged in via SSH from 192.0.2.{host}", ALL_TYPES),
    ("info", "AUTH", "User netops-sim logged out", ALL_TYPES),
    ("notice", "CONFIG", "Running configuration saved to startup configuration", ALL_TYPES),
    ("info", "NTP", "Clock synchronized to NTP server 192.0.2.5 (offset {ms} ms)", ALL_TYPES),
    ("debug", "SNMP", "SNMP poll from 192.0.2.8 answered", ALL_TYPES),
    ("info", "STATS", "Uplink utilization {pct}% in, {pct2}% out", ("router", "switch")),
    (
        "info",
        "FILTER",
        "Allowed tcp 192.0.2.{host}:{port} -> 198.51.100.{host2}:443 by policy lan-out rule {rule}",
        ("firewall",),
    ),
    ("info", "HEALTH", "CPU {pct}%, memory {pct2}%", ALL_TYPES),
]


def _random_time(rng: StableRandom, start: datetime, end: datetime) -> datetime:
    seconds = rng.randint(0, int((end - start).total_seconds()))
    return start + timedelta(seconds=seconds)


def _fill(rng: StableRandom, template: str) -> str:
    """Fill a template's placeholders with random but plausible numbers.

    Every value is drawn each time, even if the template does not use it. That keeps
    the sequence of random numbers simple and the output identical on every run.
    """
    return template.format(
        high_pct=rng.randint(85, 97),
        pct=rng.randint(5, 60),
        pct2=rng.randint(5, 60),
        temp=rng.randint(41, 46),
        count=rng.randint(3, 12),
        host=rng.randint(100, 200),
        host2=rng.randint(30, 60),
        port=rng.randint(49152, 65535),
        rule=rng.randint(10, 30),
        ms=rng.randint(1, 900),
    )


def background_alarms(rng: StableRandom, devices: list[Device]) -> list[Alarm]:
    """Old, already-cleared alarms from the two weeks before the faults."""
    start = SIMULATED_NOW - timedelta(days=14)
    end = SIMULATED_NOW - timedelta(days=1)

    alarms = []
    for _ in range(BACKGROUND_ALARM_COUNT):
        severity, alarm_type, message, types = rng.choice(ALARM_TEMPLATES)
        device = rng.choice([d for d in devices if d.device_type in types])
        raised = _random_time(rng, start, end)
        cleared = raised + timedelta(minutes=rng.randint(5, 180))
        alarms.append(
            Alarm(
                device.device_id,
                severity,
                alarm_type,
                _fill(rng, message),
                to_iso(raised),
                to_iso(cleared),
            )
        )
    return alarms + [
        Alarm(a.device_id, a.severity, a.alarm_type, a.message, a.raised_at)
        for a in FIXED_ACTIVE_ALARMS
    ]


def _is_alive(device: Device, timestamp: str) -> bool:
    """A device that is down cannot log anything after it was last seen."""
    return device.status != "down" or timestamp < device.last_seen


def background_logs(rng: StableRandom, devices: list[Device]) -> list[LogLine]:
    """Routine log lines from the 3 days before the simulated "now"."""
    start = SIMULATED_NOW - timedelta(days=3)
    end = SIMULATED_NOW - timedelta(minutes=1)

    logs = []
    for _ in range(BACKGROUND_LOG_COUNT):
        timestamp = to_iso(_random_time(rng, start, end))
        level, facility, message, types = rng.choice(LOG_TEMPLATES)
        candidates = [d for d in devices if d.device_type in types and _is_alive(d, timestamp)]
        device = rng.choice(candidates)
        logs.append(LogLine(device.device_id, timestamp, level, facility, _fill(rng, message)))
    return logs
