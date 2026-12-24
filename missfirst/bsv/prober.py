"""Pluggable probe backend (the "packet-sending module" the engine drives).

The search and scheduling code only knows a minimal :class:`Prober` interface,
so the same discovery engine can run against a deterministic synthetic world,
the ZMapv6 scanner used by Gungnir, or the Scapy ICMPv6 sender used by Luori.
The ZMap and Scapy adapters mirror the reference implementations in
``FRP_sources/Gungnir/zmapv6_runtime.py`` and ``FRP_sources/Luori/MCTS_Search/Tools.py``
and are loaded lazily so that synthetic experiments need no third-party packages.
"""

from __future__ import annotations

from typing import Dict, Protocol, Sequence


class Prober(Protocol):
    """Minimal packet-sending interface consumed by the engine."""

    protocol: str

    def probe_one(self, address: str) -> bool:
        """Send one probe and report whether it qualified as a response."""

    def probe_many(self, addresses: Sequence[str]) -> Dict[str, bool]:
        """Send many probes and return the outcome for each address."""


class SyntheticProber:
    """Deterministic probe against a :class:`~missfirst.bsv.world.World`."""

    protocol = "icmp"

    def __init__(self, world, protocol: str = "icmp"):
        self._world = world
        self.protocol = protocol

    def probe_one(self, address: str) -> bool:
        return self._world.probe(address)

    def probe_many(self, addresses: Sequence[str]) -> Dict[str, bool]:
        return {address: self._world.probe(address) for address in addresses}


class ZMapProber:
    """ZMapv6 scanner adapter, following Gungnir's ``zmapv6_runtime``.

    Requires a ZMapv6 build (``icmp6_echoscan`` / ``ipv6_tcp_synscan`` /
    ``ipv6_dns``) and non-interactive ``sudo`` on the measurement host.  It is
    an operational backend; synthetic experiments never instantiate it.
    """

    protocol = "icmp"

    def __init__(
        self,
        *,
        interface: str,
        local_ipv6: str,
        protocol: str = "icmp",
        port: int = 0,
        zmap_path: str = "zmap",
        rate_pps: int = 10000,
        gateway_mac: str | None = None,
        generated_dir: str,
        result_dir: str,
        dns_domain: str = "example.com",
    ):
        if protocol not in {"icmp", "tcp", "udp"}:
            raise ValueError(f"unsupported protocol: {protocol}")
        self.protocol = protocol
        self.interface = interface
        self.local_ipv6 = local_ipv6
        self.port = int(port)
        self.rate_pps = int(rate_pps)
        self.generated_dir = generated_dir
        self.result_dir = result_dir
        self._scanner = _make_zmap_scanner(
            interface, local_ipv6, protocol, self.port, zmap_path, rate_pps,
            gateway_mac, dns_domain,
        )

    def probe_many(self, addresses: Sequence[str]) -> Dict[str, bool]:
        import os
        import tempfile
        from pathlib import Path

        os.makedirs(self.generated_dir, exist_ok=True)
        os.makedirs(self.result_dir, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            "w", dir=self.generated_dir, suffix=".txt", delete=False, encoding="utf-8"
        ) as target_file:
            for address in addresses:
                target_file.write(address + "\n")
            target_path = target_file.name
        result_path = target_path + ".result.csv"
        try:
            self._scanner(target_path, result_path)
            active = _read_active(result_path)
            return {address: address in active for address in addresses}
        finally:
            for path in (target_path, result_path):
                try:
                    os.remove(path)
                except FileNotFoundError:
                    pass

    def probe_one(self, address: str) -> bool:
        return self.probe_many([address])[address]


def _make_zmap_scanner(interface, local_ipv6, protocol, port, zmap_path, rate_pps, gateway_mac, dns_domain):
    import subprocess

    def scan(target_path, result_path):
        command = [
            "sudo", "-n", str(zmap_path),
            "-i", interface,
            f"--ipv6-source-ip={local_ipv6}",
            f"--ipv6-target-file={target_path}",
            "-o", result_path,
            "--rate", str(rate_pps),
            "--verbosity=0",
            "--disable-syslog",
            "--output-module=csv",
            "--output-fields=saddr",
            "--output-filter=success=1 && repeat=0",
        ]
        if gateway_mac:
            command.append(f"--gateway-mac={gateway_mac}")
        if protocol == "icmp":
            command.extend(["-M", "icmp6_echoscan"])
        elif protocol == "tcp":
            command.extend(["-M", "ipv6_tcp_synscan", "-p", str(port)])
        elif protocol == "udp" and int(port) == 53:
            command.extend(["-M", "ipv6_dns", "-p", "53", "--probe-args", f"name:{dns_domain}"])
        else:
            command.extend(["-M", "ipv6_udp", "-p", str(port)])
        process = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if process.returncode != 0:
            raise RuntimeError(process.stderr.decode("utf-8", errors="replace")[-2000:])

    return scan


def _read_active(path) -> set:
    import ipaddress

    active = set()
    with open(path, encoding="utf-8") as f:
        for line in f:
            value = line.strip().split(",", 1)[0].strip()
            if value and value != "saddr":
                active.add(str(ipaddress.IPv6Address(value)))
    return active


class ScapyProber:
    """Scapy ICMPv6 sender, following Luori's ``send_icmpv6``/``make_icmpv6``."""

    protocol = "icmp"

    def __init__(self, *, timeout: float = 1.0):
        self.timeout = timeout

    def probe_many(self, addresses: Sequence[str]) -> Dict[str, bool]:
        from scapy.all import IPv6, ICMPv6EchoRequest, ICMPv6EchoReply, sr1, conf

        conf.verb = 0
        results: Dict[str, bool] = {}
        for address in addresses:
            results[address] = False
            try:
                reply = sr1(
                    IPv6(dst=address) / ICMPv6EchoRequest(),
                    verbose=False,
                    timeout=self.timeout,
                )
                if reply and ICMPv6EchoReply in reply:
                    results[address] = True
            except Exception:
                results[address] = False
        return results

    def probe_one(self, address: str) -> bool:
        return self.probe_many([address])[address]
