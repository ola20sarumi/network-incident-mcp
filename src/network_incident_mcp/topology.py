"""The simulated network: 4 sites, 20 devices and 20 links.

Everything here is invented. IP addresses come only from the three ranges that
RFC 5737 reserves for documentation: 192.0.2.0/24, 198.51.100.0/24 and
203.0.113.0/24.

Every device starts healthy ("up"). faults.py later changes the ones that break.
"""

from network_incident_mcp.models import Device, Link, Site

SITES = [
    Site("hq", "Harbor HQ", "Port Alder", "North"),
    Site("ridge", "Ridge Branch", "Ridgeford", "East"),
    Site("meadow", "Meadow Branch", "Meadowvale", "South"),
    Site("summit", "Summit Office", "Summit Falls", "West"),
]

# Invented vendor and model for each device type.
VENDORS = {
    "router": ("Corvex Networks", "CR-2200"),
    "switch": ("Altnet Systems", "AS-48X"),
    "firewall": ("Ferrogate", "FG-610"),
}

# (device_id, device_type, role, site_id, management IP)
DEVICE_ROWS = [
    # Harbor HQ: 10 devices
    ("fw-hq-01", "firewall", "edge", "hq", "192.0.2.10"),
    ("rtr-hq-01", "router", "core", "hq", "192.0.2.11"),
    ("rtr-hq-02", "router", "core", "hq", "192.0.2.12"),
    ("sw-hq-core-01", "switch", "core", "hq", "192.0.2.13"),
    ("sw-hq-dist-01", "switch", "distribution", "hq", "192.0.2.14"),
    ("sw-hq-acc-01", "switch", "access", "hq", "192.0.2.21"),
    ("sw-hq-acc-02", "switch", "access", "hq", "192.0.2.22"),
    ("sw-hq-acc-03", "switch", "access", "hq", "192.0.2.23"),
    ("sw-hq-acc-04", "switch", "access", "hq", "192.0.2.24"),
    ("sw-hq-acc-05", "switch", "access", "hq", "192.0.2.25"),
    # Ridge Branch: 4 devices
    ("fw-ridge-01", "firewall", "edge", "ridge", "198.51.100.10"),
    ("rtr-ridge-01", "router", "wan", "ridge", "198.51.100.11"),
    ("sw-ridge-dist-01", "switch", "distribution", "ridge", "198.51.100.12"),
    ("sw-ridge-acc-01", "switch", "access", "ridge", "198.51.100.13"),
    # Meadow Branch: 4 devices
    ("fw-meadow-01", "firewall", "edge", "meadow", "198.51.100.20"),
    ("rtr-meadow-01", "router", "wan", "meadow", "198.51.100.21"),
    ("sw-meadow-dist-01", "switch", "distribution", "meadow", "198.51.100.22"),
    ("sw-meadow-acc-01", "switch", "access", "meadow", "198.51.100.23"),
    # Summit Office: 2 devices
    ("rtr-summit-01", "router", "wan", "summit", "203.0.113.20"),
    ("sw-summit-01", "switch", "access", "summit", "203.0.113.21"),
]

# (upstream device, downstream device, upstream interface, downstream interface)
# "Upstream" means closer to the core of the network.
LINK_ROWS = [
    # Harbor HQ
    ("fw-hq-01", "rtr-hq-01", "eth1", "Gi0/0"),
    ("fw-hq-01", "rtr-hq-02", "eth2", "Gi0/0"),
    ("rtr-hq-01", "sw-hq-core-01", "Gi0/1", "Te1/0/1"),
    ("rtr-hq-02", "sw-hq-core-01", "Gi0/1", "Te1/0/2"),
    ("sw-hq-core-01", "sw-hq-dist-01", "Te1/0/5", "Te1/0/1"),
    ("sw-hq-dist-01", "sw-hq-acc-01", "Gi1/0/1", "Gi1/0/48"),
    ("sw-hq-dist-01", "sw-hq-acc-02", "Gi1/0/2", "Gi1/0/48"),
    ("sw-hq-dist-01", "sw-hq-acc-03", "Gi1/0/3", "Gi1/0/48"),
    ("sw-hq-dist-01", "sw-hq-acc-04", "Gi1/0/4", "Gi1/0/48"),
    ("sw-hq-dist-01", "sw-hq-acc-05", "Gi1/0/5", "Gi1/0/48"),
    # WAN links from HQ to the other sites
    ("rtr-hq-01", "rtr-ridge-01", "Tunnel3", "Tunnel0"),  # IPsec VPN tunnel
    ("rtr-hq-01", "rtr-meadow-01", "Gi0/3", "Gi0/1"),  # fibre leased line
    ("rtr-hq-02", "rtr-summit-01", "Gi0/2", "Gi0/0"),  # fibre leased line
    # Ridge Branch
    ("fw-ridge-01", "rtr-ridge-01", "eth1", "Gi0/0"),
    ("rtr-ridge-01", "sw-ridge-dist-01", "Gi0/2", "Gi1/0/1"),
    ("sw-ridge-dist-01", "sw-ridge-acc-01", "Gi1/0/2", "Gi1/0/48"),
    # Meadow Branch
    ("fw-meadow-01", "rtr-meadow-01", "eth1", "Gi0/0"),
    ("rtr-meadow-01", "sw-meadow-dist-01", "Gi0/2", "Gi1/0/1"),
    ("sw-meadow-dist-01", "sw-meadow-acc-01", "Gi1/0/2", "Gi1/0/48"),
    # Summit Office
    ("rtr-summit-01", "sw-summit-01", "Gi0/1", "Gi1/0/48"),
]


def build_topology() -> tuple[list[Site], list[Device], list[Link]]:
    """Return fresh, healthy copies of all sites, devices and links."""
    sites = [Site(s.site_id, s.name, s.city, s.region) for s in SITES]

    devices = []
    for device_id, device_type, role, site_id, mgmt_ip in DEVICE_ROWS:
        vendor, model = VENDORS[device_type]
        devices.append(Device(device_id, device_type, role, vendor, model, site_id, mgmt_ip))

    links = [Link(*row) for row in LINK_ROWS]
    return sites, devices, links
