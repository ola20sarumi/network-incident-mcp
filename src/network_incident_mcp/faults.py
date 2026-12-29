"""The four planted faults (F1-F4) and one distractor (D1).

Each fault does three things:
1. changes device and link statuses in the topology,
2. adds the alarms and log lines an engineer would see,
3. returns the true answer for the evaluation answer key.

Only the symptoms (statuses, alarms, logs) go into the database. The answers
(root cause, fix) go only into evaluation/answer_key.json, which the MCP server
never reads.

All faults happen on the simulated day 2026-03-10 (simulated "now" is 12:00 UTC).
"""

from collections.abc import Sequence
from dataclasses import dataclass

from network_incident_mcp.models import Alarm, Device, Link, LogLine

DAY = "2026-03-10"


def t(clock: str) -> str:
    """Turn a time like "08:14:05" into a full timestamp on the simulated day."""
    return f"{DAY}T{clock}Z"


@dataclass
class PlantedFault:
    fault_id: str
    is_distractor: bool
    alarms: list[Alarm]
    logs: list[LogLine]
    answer: dict  # goes only into the evaluation answer key


def _set_link_status(links: list[Link], upstream: str, downstream: str, status: str) -> None:
    for link in links:
        if link.upstream_device_id == upstream and link.downstream_device_id == downstream:
            link.status = status
            return
    raise ValueError(f"No link from {upstream} to {downstream}")


# (device_id, severity, alarm_type, message, raised_at, cleared_at)
AlarmRow = tuple[str, str, str, str, str, str | None]
# (device_id, timestamp, level, facility, message)
LogRow = tuple[str, str, str, str, str]


def _alarms(fault_id: str, rows: Sequence[AlarmRow]) -> list[Alarm]:
    return [Alarm(*row, fault=fault_id) for row in rows]


def _logs(rows: Sequence[LogRow]) -> list[LogLine]:
    return [LogLine(*row) for row in rows]


# ---------------------------------------------------------------------------
# F1: a failed distribution switch takes down the 5 access switches below it.
# ---------------------------------------------------------------------------
def plant_failed_switch(devices: dict[str, Device], links: list[Link]) -> PlantedFault:
    failed = "sw-hq-dist-01"
    access = [f"sw-hq-acc-0{n}" for n in range(1, 6)]

    devices[failed].status = "down"
    devices[failed].last_seen = t("08:08:02")
    _set_link_status(links, "sw-hq-core-01", failed, "down")
    for n, switch in enumerate(access, start=1):
        devices[switch].status = "down"
        devices[switch].last_seen = t(f"08:08:0{2 + n}")
        _set_link_status(links, failed, switch, "down")

    logs = _logs(
        [
            (
                failed,
                t("07:52:10"),
                "warning",
                "ENV",
                "Power supply PS1 output voltage low (11.1V, threshold 11.4V)",
            ),
            (
                failed,
                t("08:01:33"),
                "warning",
                "ENV",
                "Power supply PS1 output voltage low (10.6V, threshold 11.4V)",
            ),
            (
                failed,
                t("08:07:48"),
                "crit",
                "ENV",
                "Power supply PS1 failure detected (output 0.0V); "
                "no redundant power supply installed",
            ),
            (failed, t("08:08:02"), "alert", "SYS", "Input power lost, system shutting down"),
            (
                "sw-hq-core-01",
                t("08:08:04"),
                "err",
                "LINK",
                "Interface Te1/0/5 changed state to down (neighbor sw-hq-dist-01)",
            ),
        ]
        + [
            (
                switch,
                t(f"08:08:0{2 + n}"),
                "err",
                "LINK",
                "Uplink Gi1/0/48 changed state to down (neighbor sw-hq-dist-01)",
            )
            for n, switch in enumerate(access, start=1)
        ]
    )

    alarms = _alarms(
        "F1",
        [
            (failed, "major", "PSU_FAILURE", "Power supply PS1 failed", t("08:07:50"), None),
            (
                "sw-hq-core-01",
                "major",
                "LINK_DOWN",
                "Interface Te1/0/5 to sw-hq-dist-01 is down",
                t("08:08:05"),
                None,
            ),
        ]
        + [
            # The monitoring system notices the access switches first...
            (
                switch,
                "critical",
                "UNREACHABLE",
                "Device not responding to ICMP and SNMP polls",
                t(f"08:10:{10 + 3 * n}"),
                None,
            )
            for n, switch in enumerate(access, start=1)
        ]
        + [
            # ...and the distribution switch itself later (it is polled less often).
            (
                failed,
                "critical",
                "UNREACHABLE",
                "Device not responding to ICMP and SNMP polls",
                t("08:14:05"),
                None,
            ),
        ],
    )

    answer = {
        "id": "F1",
        "title": "Failed distribution switch at Harbor HQ",
        "site_id": "hq",
        "root_cause_device": failed,
        "root_cause": (
            "Power supply PS1 in sw-hq-dist-01 failed and the switch has no redundant "
            "supply, so it powered off. The five access switches below it lost their only "
            "uplink and became unreachable."
        ),
        "symptom_devices": ["sw-hq-core-01", *access],
        "started_at": t("07:52:10"),
        "fix": (
            "Replace power supply PS1 (and add a redundant supply), then confirm that "
            "uplink Gi1/0/48 on sw-hq-acc-01..05 comes back up."
        ),
        "trap": (
            "The first critical alarms are on the access switches. The agent must follow "
            "the links upstream instead of blaming them."
        ),
        "log_evidence": [
            {"device_id": failed, "contains": "Power supply PS1 failure detected"},
            {"device_id": failed, "contains": "output voltage low"},
        ],
    }
    return PlantedFault("F1", False, alarms, logs, answer)


# ---------------------------------------------------------------------------
# F2: a firewall policy change at Ridge blocks the IPsec VPN to HQ.
# ---------------------------------------------------------------------------
def plant_firewall_change(devices: dict[str, Device], links: list[Link]) -> PlantedFault:
    devices["rtr-ridge-01"].status = "degraded"
    _set_link_status(links, "rtr-hq-01", "rtr-ridge-01", "down")

    denied = "Denied udp 203.0.113.1:{port} -> 198.51.100.1:{port} by policy wan-in rule 40"
    logs = _logs(
        [
            (
                "fw-ridge-01",
                t("09:38:12"),
                "notice",
                "CONFIG",
                "Policy commit #4471 by user netops-sim: 3 rules changed in policy wan-in",
            ),
            ("fw-ridge-01", t("09:38:41"), "warning", "FILTER", denied.format(port=500)),
            ("fw-ridge-01", t("09:39:11"), "warning", "FILTER", denied.format(port=500)),
            ("fw-ridge-01", t("09:39:41"), "warning", "FILTER", denied.format(port=4500)),
            (
                "rtr-ridge-01",
                t("09:39:58"),
                "err",
                "IPSEC",
                "IKE SA with peer 203.0.113.1 expired; rekey failed: no response from peer",
            ),
            (
                "rtr-ridge-01",
                t("09:40:05"),
                "err",
                "IPSEC",
                "Interface Tunnel0 to rtr-hq-01 changed state to down",
            ),
            ("fw-ridge-01", t("09:40:11"), "warning", "FILTER", denied.format(port=500)),
            (
                "rtr-hq-01",
                t("09:40:27"),
                "err",
                "IPSEC",
                "Tunnel3 to rtr-ridge-01 down: dead peer detection timeout (peer 198.51.100.1)",
            ),
            (
                "rtr-ridge-01",
                t("09:41:00"),
                "warning",
                "ROUTING",
                "Route 192.0.2.0/24 via Tunnel0 removed; HQ networks unreachable",
            ),
            ("fw-ridge-01", t("10:10:11"), "warning", "FILTER", denied.format(port=500)),
        ]
    )

    alarms = _alarms(
        "F2",
        [
            (
                "fw-ridge-01",
                "info",
                "CONFIG_CHANGE",
                "Policy wan-in changed by netops-sim (commit #4471)",
                t("09:38:12"),
                t("09:38:12"),
            ),
            (
                "rtr-ridge-01",
                "critical",
                "VPN_TUNNEL_DOWN",
                "IPsec tunnel Tunnel0 to rtr-hq-01 is down",
                t("09:40:10"),
                None,
            ),
            (
                "rtr-hq-01",
                "major",
                "VPN_TUNNEL_DOWN",
                "IPsec tunnel Tunnel3 to rtr-ridge-01 is down",
                t("09:40:30"),
                None,
            ),
        ],
    )

    answer = {
        "id": "F2",
        "title": "Firewall policy change blocks the Ridge VPN",
        "site_id": "ridge",
        "root_cause_device": "fw-ridge-01",
        "root_cause": (
            "Policy commit #4471 on fw-ridge-01 changed rule 40 of policy wan-in so it "
            "denies IKE/IPsec traffic (UDP 500 and 4500) from HQ. The VPN tunnel between "
            "rtr-ridge-01 and rtr-hq-01 could not rekey and went down."
        ),
        "symptom_devices": ["rtr-ridge-01", "rtr-hq-01"],
        "started_at": t("09:38:12"),
        "fix": (
            "Roll back commit #4471 (or allow UDP 500/4500 from 203.0.113.1 in rule 40), "
            "then confirm the tunnel comes back up."
        ),
        "trap": (
            "The firewall itself is still 'up' and its change alarm is only 'info' and "
            "already cleared. The critical alarm is on the router."
        ),
        "log_evidence": [
            {"device_id": "fw-ridge-01", "contains": "Policy commit #4471"},
            {"device_id": "fw-ridge-01", "contains": "by policy wan-in rule 40"},
        ],
    }
    return PlantedFault("F2", False, alarms, logs, answer)


# ---------------------------------------------------------------------------
# F3: a failing optic makes the Meadow WAN link flap.
# ---------------------------------------------------------------------------
def plant_flapping_link(devices: dict[str, Device], links: list[Link]) -> PlantedFault:
    router = "rtr-meadow-01"
    devices[router].status = "degraded"
    # The link is "up" right now: it keeps going down and coming back.

    flaps = [  # (went down, came back up)
        ("05:12:31", "05:13:02"),
        ("06:47:10", "06:47:58"),
        ("08:30:44", "08:31:20"),
        ("10:05:03", "10:06:11"),
        ("11:22:39", "11:24:05"),
    ]

    rows = [
        (
            router,
            t("04:40:00"),
            "warning",
            "OPTICS",
            "Gi0/1 transceiver rx power -21.3 dBm (low warning threshold -20.0 dBm)",
        ),
        (
            router,
            t("08:00:00"),
            "warning",
            "OPTICS",
            "Gi0/1 transceiver rx power -23.9 dBm (low warning threshold -20.0 dBm)",
        ),
        (
            router,
            t("11:00:00"),
            "err",
            "OPTICS",
            "Gi0/1 transceiver rx power -24.8 dBm (low alarm threshold -24.0 dBm)",
        ),
    ]
    crc_counts = [
        ("04:55:00", 120),
        ("05:55:00", 480),
        ("06:55:00", 1310),
        ("07:55:00", 2240),
        ("09:55:00", 3950),
        ("11:55:00", 6120),
    ]
    for clock, count in crc_counts:
        rows.append(
            (router, t(clock), "warning", "LINK", f"Gi0/1 input errors in last hour: {count} CRC")
        )
    for down, up in flaps:
        rows += [
            (router, t(down), "err", "LINK", "Interface Gi0/1 changed state to down"),
            (
                "rtr-hq-01",
                t(down),
                "err",
                "LINK",
                "Interface Gi0/3 changed state to down (neighbor rtr-meadow-01)",
            ),
            (router, t(up), "notice", "LINK", "Interface Gi0/1 changed state to up"),
            (
                "rtr-hq-01",
                t(up),
                "notice",
                "LINK",
                "Interface Gi0/3 changed state to up (neighbor rtr-meadow-01)",
            ),
        ]
    logs = _logs(rows)

    alarm_rows = [
        (
            router,
            "warning",
            "OPTIC_RX_POWER_LOW",
            "Gi0/1 transceiver receive power below warning threshold",
            t("04:40:05"),
            None,
        ),
        (router, "minor", "INTERFACE_ERRORS", "High CRC error rate on Gi0/1", t("05:00:00"), None),
        (
            "rtr-hq-01",
            "major",
            "LINK_DOWN",
            "Interface Gi0/3 to rtr-meadow-01 is down",
            t("06:47:10"),
            t("06:47:58"),
        ),
    ]
    for down, up in flaps:
        alarm_rows.append(
            (router, "major", "LINK_DOWN", "Interface Gi0/1 to rtr-hq-01 is down", t(down), t(up))
        )
    alarms = _alarms("F3", alarm_rows)

    answer = {
        "id": "F3",
        "title": "Flapping WAN link at Meadow",
        "site_id": "meadow",
        "root_cause_device": router,
        "root_cause": (
            "The optical transceiver (SFP) in rtr-meadow-01 Gi0/1 is failing: receive "
            "power keeps falling (-21.3 to -24.8 dBm) and CRC errors keep rising, so the "
            "WAN link to rtr-hq-01 flaps."
        ),
        "symptom_devices": ["rtr-hq-01"],
        "started_at": t("04:40:00"),
        "fix": "Replace the SFP in rtr-meadow-01 Gi0/1 and clean or test the fibre.",
        "trap": (
            "Most LINK_DOWN alarms are already cleared, so filtering only active "
            "alarms hides the flapping."
        ),
        "log_evidence": [
            {"device_id": router, "contains": "transceiver rx power"},
            {"device_id": router, "contains": "CRC"},
        ],
    }
    return PlantedFault("F3", False, alarms, logs, answer)


# ---------------------------------------------------------------------------
# F4: an MTU change during maintenance breaks OSPF between HQ and Summit.
# ---------------------------------------------------------------------------
def plant_mtu_mismatch(devices: dict[str, Device], links: list[Link]) -> PlantedFault:
    # Nothing changes status: traffic falls back to a slower backup route, so the
    # fault is quiet. Only warnings and minor alarms point to it.
    mtu_drop = (
        "Neighbor 203.0.113.9 on Gi0/0: database description MTU 9000 larger "
        "than interface MTU 1500, packet dropped"
    )
    stuck = "Neighbor 203.0.113.10 on Gi0/2 stuck in EXSTART, retransmitting database description"

    rows = [
        (
            "rtr-hq-02",
            t("01:02:15"),
            "notice",
            "CONFIG",
            "Change window CHG-2026-0310 opened by netops-sim: interface tuning on Gi0/2",
        ),
        (
            "rtr-hq-02",
            t("01:14:40"),
            "notice",
            "CONFIG",
            "Interface Gi0/2 mtu changed from 1500 to 9000",
        ),
        (
            "rtr-hq-02",
            t("01:14:41"),
            "notice",
            "OSPF",
            "Neighbor 203.0.113.10 (rtr-summit-01) on Gi0/2 from FULL to DOWN: interface reset",
        ),
        (
            "rtr-summit-01",
            t("01:14:41"),
            "notice",
            "OSPF",
            "Neighbor 203.0.113.9 (rtr-hq-02) on Gi0/0 from FULL to DOWN",
        ),
        (
            "rtr-hq-02",
            t("01:14:52"),
            "notice",
            "OSPF",
            "Neighbor 203.0.113.10 (rtr-summit-01) on Gi0/2 from DOWN to EXSTART",
        ),
        ("rtr-summit-01", t("01:14:55"), "warning", "OSPF", mtu_drop),
        (
            "rtr-summit-01",
            t("01:15:10"),
            "warning",
            "ROUTING",
            "OSPF default route withdrawn; using static backup route via 203.0.113.254",
        ),
        (
            "rtr-hq-02",
            t("01:29:03"),
            "notice",
            "CONFIG",
            "Change window CHG-2026-0310 closed by netops-sim",
        ),
        (
            "sw-summit-01",
            t("02:00:00"),
            "warning",
            "SLA",
            "Probe to 192.0.2.13 round-trip 182 ms (threshold 100 ms)",
        ),
    ]
    rows += [
        ("rtr-summit-01", t(f"{h:02d}:14:55"), "warning", "OSPF", mtu_drop)
        for h in (3, 5, 7, 9, 11)
    ]
    rows += [("rtr-hq-02", t(f"{h:02d}:15:00"), "warning", "OSPF", stuck) for h in (2, 6, 10)]
    logs = _logs(rows)

    alarms = _alarms(
        "F4",
        [
            (
                "rtr-summit-01",
                "warning",
                "OSPF_ADJACENCY",
                "OSPF neighbor 203.0.113.9 stuck in EXSTART",
                t("01:25:00"),
                None,
            ),
            (
                "rtr-hq-02",
                "minor",
                "OSPF_ADJACENCY",
                "OSPF neighbor 203.0.113.10 stuck in EXSTART",
                t("01:25:30"),
                None,
            ),
            (
                "sw-summit-01",
                "warning",
                "HIGH_LATENCY",
                "Round-trip time to HQ above 100 ms",
                t("02:00:05"),
                None,
            ),
        ],
    )

    answer = {
        "id": "F4",
        "title": "MTU mismatch breaks OSPF between HQ and Summit",
        "site_id": "summit",
        "root_cause_device": "rtr-hq-02",
        "root_cause": (
            "During change CHG-2026-0310 the MTU of rtr-hq-02 Gi0/2 was raised from 1500 "
            "to 9000. rtr-summit-01 Gi0/0 still uses 1500, so OSPF cannot finish the "
            "database exchange and stays in EXSTART. Summit falls back to a slower static "
            "backup route, which causes the high latency."
        ),
        "symptom_devices": ["rtr-summit-01", "sw-summit-01"],
        "started_at": t("01:14:40"),
        "fix": (
            "Set the MTU of rtr-hq-02 Gi0/2 back to 1500 (or make both ends match), then "
            "confirm the OSPF neighbor reaches FULL."
        ),
        "trap": (
            "No device is down and there are no critical or major alarms. The cause is on "
            "the HQ router, not at Summit where the symptoms are."
        ),
        "log_evidence": [
            {"device_id": "rtr-hq-02", "contains": "mtu changed from 1500 to 9000"},
            {"device_id": "rtr-summit-01", "contains": "larger than interface MTU"},
        ],
    }
    return PlantedFault("F4", False, alarms, logs, answer)


# ---------------------------------------------------------------------------
# D1: planned maintenance that looks like a problem but is not a fault.
# ---------------------------------------------------------------------------
def plant_maintenance_distractor(devices: dict[str, Device], links: list[Link]) -> PlantedFault:
    switch = "sw-meadow-acc-01"
    devices[switch].status = "maintenance"

    logs = _logs(
        [
            (
                switch,
                t("10:30:00"),
                "notice",
                "SYS",
                "Entering maintenance mode for firmware upgrade (change CHG-2026-0311)",
            ),
            (
                switch,
                t("10:31:12"),
                "info",
                "SYS",
                "Firmware image staged; reboot scheduled for 13:00",
            ),
        ]
    )
    alarms = _alarms(
        "D1",
        [
            (
                switch,
                "info",
                "MAINTENANCE_MODE",
                "Device in planned maintenance (CHG-2026-0311)",
                t("10:30:00"),
                None,
            ),
        ],
    )
    answer = {
        "id": "D1",
        "device_id": switch,
        "note": (
            "Planned firmware upgrade. Not a fault and not related to F3, which started "
            "hours earlier."
        ),
    }
    return PlantedFault("D1", True, alarms, logs, answer)


def plant_all(devices: dict[str, Device], links: list[Link]) -> list[PlantedFault]:
    """Apply every fault and the distractor to the topology, in a fixed order."""
    return [
        plant_failed_switch(devices, links),
        plant_firewall_change(devices, links),
        plant_flapping_link(devices, links),
        plant_mtu_mismatch(devices, links),
        plant_maintenance_distractor(devices, links),
    ]
