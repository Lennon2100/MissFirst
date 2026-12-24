"""Offline statistics for published IPv6 catalogs. Python 3.10+, standard library."""
import argparse
import gzip
import json
import re
from ipaddress import IPv6Network
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parent.parent
SNAPSHOT = "routeviews-rv6-20261017-1000"
BGP = ROOT / "results" / (SNAPSHOT + ".pfx2as.gz")
WATCHER = ROOT / "FRP_sources" / "FRP-watcher"


def prefix(text):
    n = IPv6Network(text, strict=False)
    return int(n.network_address), n.prefixlen


def union_stats(prefixes):
    # Sorted CIDRs are either nested or disjoint. Equal starts put the parent first.
    end = volume = outer = 0
    for start, length in sorted(prefixes):
        if start >= end:
            size = 1 << (128 - length)
            end = start + size
            outer += 1
            volume += size
    return outer, volume


def bgp_stats():
    with gzip.open(BGP, "rb") as f:
        raw = f.read()
    plain = BGP.with_suffix("")
    copies = (plain / plain.name, ROOT / (SNAPSHOT + ".txt"))
    matches = {str(p.relative_to(ROOT)): raw == p.read_bytes() if p.exists() else None
               for p in copies}
    networks, origins = set(), set()
    rows = multi = 0
    for line in raw.decode("ascii").splitlines():
        ip, length, field = line.split()
        networks.add(prefix(ip + "/" + length))
        asns = set(map(int, re.split("[_,]", field)))
        origins.update(asns)
        multi += len(asns) > 1
        rows += 1
    outer, _ = union_stats(networks)
    return dict(file=BGP.name, copies_equal=matches, rows=rows, distinct=len(networks),
                outer=outer, contained=len(networks)-outer, origin_asns=len(origins),
                multi_origin_rows=multi)


def load_catalog(path):
    items = set()
    rows = 0
    with path.open(encoding="utf-8-sig") as f:
        for line in f:
            text = line.partition("#")[0].strip()
            if text:
                items.add(prefix(text))
                rows += 1
    return rows, items


def summarize(items):
    outer, volume = union_stats(items)
    return dict(distinct=len(items), outer=outer, addresses=volume)


def overlap(a, b, volume_a, volume_b):
    _, combined = union_stats(a | b)
    shared = volume_a + volume_b - combined
    return dict(common_cidrs=len(a & b), shared_addresses=shared,
                only_a=volume_a-shared, only_b=volume_b-shared,
                address_jaccard=shared / combined if combined else None)


def compare(a, b):
    ar, left = load_catalog(a)
    br, right = load_catalog(b)
    sa, sb = summarize(left), summarize(right)
    return dict(a=dict(file=a.name, rows=ar, **sa), b=dict(file=b.name, rows=br, **sb),
                overlap=overlap(left, right, sa["addresses"], sb["addresses"]))


def publications():
    luori = {p.stem[4:]: p for p in (WATCHER/"server_Luori").glob("FRP_*.txt")}
    results = {}
    for protocol in ("ICMPv6", "TCP80"):
        folder = WATCHER / "server_gungnir" / protocol
        g = {p.stem[:10]: p for p in folder.glob(f"????-??-??-{protocol}.txt")}
        common = sorted(luori.keys() & g.keys())
        results[protocol] = dict(latest_luori=max(luori), latest_gungnir=max(g),
                                 common_dates=common,
                                 last_common=compare(luori[common[-1]], g[common[-1]]) if common else None)
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalogs", nargs="*", type=Path, help="optional pair of offline CIDR lists")
    args = parser.parse_args()
    if len(args.catalogs) not in (0, 2):
        parser.error("supply two lists or no arguments")
    start = perf_counter()
    result = compare(*args.catalogs) if args.catalogs else dict(bgp=bgp_stats(), watcher=publications())
    result["elapsed_seconds"] = round(perf_counter()-start, 3)
    print(json.dumps(result, ensure_ascii=False, indent=2))
