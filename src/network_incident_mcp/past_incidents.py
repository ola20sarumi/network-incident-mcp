"""30 past, resolved incidents with symptoms, root cause and fix.

These are the "history" an engineer (or the RAG tool in Phase 5) can learn from.
Some look similar to the planted faults, but none of them is a copy, so the
history is a hint, not the answer.

Each incident comes from one of 12 templates, filled in with a device chosen by
the seeded random number generator.
"""

from datetime import UTC, datetime, timedelta
from typing import NotRequired, TypedDict

from network_incident_mcp.config import to_iso
from network_incident_mcp.models import Device, Incident, Site
from network_incident_mcp.stable_random import StableRandom

INCIDENT_COUNT = 30
HISTORY_START = datetime(2025, 1, 1, tzinfo=UTC)
HISTORY_END = datetime(2026, 2, 28, tzinfo=UTC)


class IncidentTemplate(TypedDict):
    """One kind of past incident. {device} and {site} are filled in later."""

    title: str
    severity: str
    device_types: tuple[str, ...]  # the kinds of device this incident can happen on
    symptoms: str
    root_cause: str
    resolution: str
    # True for the four kinds of incident that look like a planted fault (F1-F4).
    resembles_planted_fault: NotRequired[bool]
    # Sites where this incident cannot happen (e.g. HQ cannot lose its VPN to HQ).
    exclude_sites: NotRequired[tuple[str, ...]]


# The devices where the planted faults happen. A past incident that looks like a
# planted fault is never placed on one of these, so the history can hint at the
# kind of cause but never names the faulty device. Without this rule, three of
# the four faults had a past incident with the same cause on the same device.
PLANTED_FAULT_DEVICES = {"sw-hq-dist-01", "fw-ridge-01", "rtr-meadow-01", "rtr-hq-02"}

TEMPLATES: list[IncidentTemplate] = [
    {
        "title": "Switches unreachable after power supply failure on {device}",
        "resembles_planted_fault": True,
        "severity": "critical",
        "device_types": ("switch",),
        "symptoms": "Several devices at {site} stopped answering polls within one minute. "
        "Uplink-down alarms on the neighbours of {device}.",
        "root_cause": "The only power supply in {device} failed and the switch powered off.",
        "resolution": "Replaced the power supply and installed a second, redundant unit.",
    },
    {
        "title": "VPN to HQ down after firewall change at {site}",
        "exclude_sites": ("hq",),
        "resembles_planted_fault": True,
        "severity": "major",
        "device_types": ("firewall",),
        "symptoms": "Branch users at {site} could not reach HQ applications. IPsec tunnel "
        "down alarms; local internet access still worked.",
        "root_cause": "A policy update on {device} removed the rule that allowed IKE "
        "(UDP 500/4500) from the HQ peer.",
        "resolution": "Rolled back the policy commit and added a review step for WAN rules.",
    },
    {
        "title": "WAN link flapping on {device}",
        "resembles_planted_fault": True,
        "severity": "major",
        "device_types": ("router",),
        "symptoms": "Repeated link up/down alarms on the WAN interface of {device}, rising "
        "input errors and short outages for users at {site}.",
        "root_cause": "Dirty fibre connector on the WAN interface of {device} caused high "
        "attenuation and CRC errors.",
        "resolution": "Cleaned the connector and patch lead; errors stopped.",
    },
    {
        "title": "OSPF adjacency stuck after interface change on {device}",
        "resembles_planted_fault": True,
        "severity": "minor",
        "device_types": ("router",),
        "symptoms": "OSPF neighbor of {device} stuck in EXSTART/EXCHANGE. Traffic used a "
        "backup route with higher latency.",
        "root_cause": "MTU on {device} did not match its neighbor after a configuration change.",
        "resolution": "Aligned the MTU on both ends; adjacency returned to FULL.",
    },
    {
        "title": "Broadcast storm at {site}",
        "severity": "critical",
        "device_types": ("switch",),
        "symptoms": "High CPU on {device}, very slow network for all users at {site}, MAC "
        "address flapping messages.",
        "root_cause": "A desk switch plugged in with two cables created a loop; spanning tree "
        "was disabled on the access port of {device}.",
        "resolution": "Removed the loop and enabled BPDU guard on access ports.",
    },
    {
        "title": "Carrier outage on WAN circuit of {device}",
        "severity": "major",
        "device_types": ("router",),
        "symptoms": "WAN interface on {device} down with no local errors before the outage. "
        "{site} cut off from HQ.",
        "root_cause": "Fibre cut in the carrier network outside the building.",
        "resolution": "Carrier repaired the fibre; traffic used the backup VPN meanwhile.",
    },
    {
        "title": "Remote-access VPN logins failing on {device}",
        "severity": "major",
        "device_types": ("firewall",),
        "symptoms": "Remote users could not connect; certificate errors in the VPN client.",
        "root_cause": "The VPN server certificate on {device} had expired.",
        "resolution": "Installed a renewed certificate and added an expiry reminder.",
    },
    {
        "title": "Overheating shutdown of {device}",
        "severity": "major",
        "device_types": ("switch", "router"),
        "symptoms": "Temperature and fan alarms on {device} for two days, then a reboot.",
        "root_cause": "A failed fan in {device} let the inlet temperature rise above the "
        "shutdown limit.",
        "resolution": "Replaced the fan tray and cleaned dust filters.",
    },
    {
        "title": "Slow routing and crashes on {device}",
        "severity": "major",
        "device_types": ("router",),
        "symptoms": "Memory use on {device} grew for weeks until routing processes restarted.",
        "root_cause": "A memory leak in the running firmware version.",
        "resolution": "Upgraded the firmware to the fixed release.",
    },
    {
        "title": "Intermittent connectivity for a VLAN at {site}",
        "severity": "minor",
        "device_types": ("switch",),
        "symptoms": "Users on one VLAN lost connectivity for seconds at a time; duplicate "
        "address warnings in the logs of {device}.",
        "root_cause": "A new printer was given the same static IP as the VLAN gateway.",
        "resolution": "Changed the printer address and reserved gateway IPs in DHCP.",
    },
    {
        "title": "Admin logins rejected on {device}",
        "severity": "minor",
        "device_types": ("firewall", "router"),
        "symptoms": "Administrators could not log in; authentication server rejected tokens.",
        "root_cause": "The clock on {device} drifted after NTP became unreachable, so "
        "time-based tokens were rejected.",
        "resolution": "Restored NTP reachability and added a second NTP server.",
    },
    {
        "title": "New office floor without network at {site}",
        "severity": "minor",
        "device_types": ("switch",),
        "symptoms": "Ports on {device} were up but clients got no IP address.",
        "root_cause": "The uplink of {device} was missing the new VLAN after a change.",
        "resolution": "Added the VLAN to the uplink trunk and updated the change checklist.",
    },
]


def past_incidents(rng: StableRandom, devices: list[Device], sites: list[Site]) -> list[Incident]:
    site_names = {s.site_id: s.name for s in sites}

    incidents = []
    for i in range(INCIDENT_COUNT):
        template = TEMPLATES[i % len(TEMPLATES)]  # every template is used 2 or 3 times
        candidates = [d for d in devices if d.device_type in template["device_types"]]
        if template.get("resembles_planted_fault", False):
            candidates = [d for d in candidates if d.device_id not in PLANTED_FAULT_DEVICES]
        excluded_sites = template.get("exclude_sites", ())
        candidates = [d for d in candidates if d.site_id not in excluded_sites]
        device = rng.choice(candidates)
        names = {"device": device.device_id, "site": site_names[device.site_id]}

        opened = HISTORY_START + timedelta(
            seconds=rng.randint(0, int((HISTORY_END - HISTORY_START).total_seconds()))
        )
        resolved = opened + timedelta(minutes=rng.randint(30, 600))

        incidents.append(
            Incident(
                incident_id="",  # numbered below, once sorted by date
                title=template["title"].format(**names),
                severity=template["severity"],
                site_id=device.site_id,
                opened_at=to_iso(opened),
                resolved_at=to_iso(resolved),
                symptoms=template["symptoms"].format(**names),
                root_cause=template["root_cause"].format(**names),
                resolution=template["resolution"],
                device_ids=[device.device_id],
            )
        )

    incidents.sort(key=lambda inc: inc.opened_at)
    for number, incident in enumerate(incidents, start=1001):
        incident.incident_id = f"INC-{number}"
    return incidents
