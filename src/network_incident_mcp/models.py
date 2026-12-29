"""Plain data classes for the simulated network.

Each class matches one database table. They only hold data; the logic that
creates them lives in topology.py, faults.py, background.py and past_incidents.py.
"""

from dataclasses import dataclass, field

# Healthy devices were last seen 30 seconds before the simulated "now".
DEFAULT_LAST_SEEN = "2026-03-10T11:59:30Z"


@dataclass
class Site:
    site_id: str
    name: str
    city: str
    region: str


@dataclass
class Device:
    device_id: str
    device_type: str  # router | switch | firewall
    role: str  # edge | core | wan | distribution | access
    vendor: str
    model: str
    site_id: str
    mgmt_ip: str
    status: str = "up"  # up | down | degraded | maintenance
    last_seen: str = DEFAULT_LAST_SEEN

    @property
    def hostname(self) -> str:
        # ".example" is a top-level domain reserved for documentation (RFC 2606).
        return f"{self.device_id}.{self.site_id}.example"


@dataclass
class Link:
    upstream_device_id: str
    downstream_device_id: str
    upstream_interface: str
    downstream_interface: str
    status: str = "up"  # up | down


@dataclass
class Alarm:
    device_id: str
    severity: str  # critical | major | minor | warning | info
    alarm_type: str
    message: str
    raised_at: str
    cleared_at: str | None = None  # None means the alarm is still active
    # Which planted fault this alarm belongs to (e.g. "F1"). It is used only to
    # build the evaluation answer key and is NOT written to the database.
    fault: str | None = None


@dataclass
class LogLine:
    device_id: str
    timestamp: str
    level: str  # syslog level: emerg, alert, crit, err, warning, notice, info, debug
    facility: str
    message: str


@dataclass
class Incident:
    incident_id: str
    title: str
    severity: str
    site_id: str
    opened_at: str
    resolved_at: str
    symptoms: str
    root_cause: str
    resolution: str
    device_ids: list[str] = field(default_factory=list)
