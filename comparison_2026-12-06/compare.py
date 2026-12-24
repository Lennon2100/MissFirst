"""Descriptive statistics on published catalogs and optional local results."""
import argparse
import csv
import gzip
import json
import re
import sys
from collections import Counter
from itertools import combinations
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from catalog import BGP, load_catalog, overlap, prefix, union_stats

SOURCES = {
    "Luori (协议未注明)": "server_Luori/FRP_2026-12-06.txt",
    "Gungnir ICMPv6": "server_gungnir/ICMPv6/2026-12-06-ICMPv6.txt",
    "Gungnir TCP/80": "server_gungnir/TCP80/2026-12-06-TCP80.txt",
}


def routes():
    table = {}
    with gzip.open(BGP, "rt", encoding="ascii") as src:
        for row in src:
            address, length, origins = row.split()
            key = prefix(address + "/" + length)
            table[key] = tuple(map(int, re.split("[_,]", origins)))
    return table


def attribution(items, table):
    roots, asns = set(), set()
    specific, subroots, subas = set(), set(), set()
    missing = exact = multi = 0
    for start, length in items:
        for n in range(length, -1, -1):
            key = (start >> (128-n) << (128-n), n)
            if key in table:
                roots.add(key)
                asns.update(table[key])
                exact += n == length
                if n < length:
                    specific.add((start,length))
                    subroots.add(key)
                    subas.update(table[key])
                multi += len(set(table[key])) > 1
                break
        else:
            missing += 1
    return specific, {"归属公告数": len(roots), "起源ASN数": len(asns), "等长公告CIDR": exact,
            "更具体CIDR": len(items)-missing-exact, "未匹配CIDR": missing,
            "多起源CIDR": multi, "更具体子集公告数":len(subroots), "更具体子集ASN数":len(subas)}


def percent(a, b):
    return 100*a/b if b else None


def describe(rows, items, info):
    outer, volume = union_stats(items)
    short, space = union_stats(x for x in items if x[1] <= 48)
    return {"有效记录": rows, "唯一CIDR": len(items), "重复记录": rows-len(items),
            "被包含CIDR": len(items)-outer, "去包含后CIDR": outer,
            "地址并集_10^31": volume/10**31, "去包含后长度不超过48": short,
            "短前缀条数占比%": percent(short,outer), "短前缀地址占比%": percent(space,volume),
            **info, "地址并集_精确整数": volume}


def pair(name_a, name_b, a, b):
    va, vb = union_stats(a)[1], union_stats(b)[1]
    r = overlap(a,b,va,vb)
    s = r["shared_addresses"]
    return {"A":name_a, "B":name_b, "共同CIDR":r["common_cidrs"],
            "CIDR_Jaccard%":percent(r["common_cidrs"],len(a|b)),
            "地址_Jaccard%":percent(s,va+vb-s), "交集占A%":percent(s,va),
            "交集占B%":percent(s,vb), "共同地址":s, "仅A地址":va-s,
            "仅B地址":vb-s, "并集地址":va+vb-s}


def write_csv(path, records):
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=records[0].keys())
        writer.writeheader()
        writer.writerows(records)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--icmpv6", type=Path)
    parser.add_argument("--tcp80", type=Path)
    args = parser.parse_args()
    files = {name:HERE/"source"/path for name,path in SOURCES.items()}
    if args.icmpv6:
        files["MissFirst ICMPv6"] = args.icmpv6
    if args.tcp80:
        files["MissFirst TCP/80"] = args.tcp80
    out = HERE/"with_missfirst" if args.icmpv6 or args.tcp80 else HERE
    out.mkdir(exist_ok=True)
    table, sets, stats, lengths = routes(), {}, [], []
    subsets = {}
    for name, path in files.items():
        rows, items = load_catalog(path)
        sets[name] = items
        subsets[name], info = attribution(items,table)
        outer, volume = union_stats(subsets[name])
        stats.append({"目录":name,"文件":path.name,**describe(rows,items,info),
                      "更具体子集去包含后CIDR":outer,"更具体子集地址_10^31":volume/10**31,
                      "更具体子集地址_精确整数":volume})
        histogram = Counter(n for _,n in items)
        lengths.extend({"目录":name,"前缀长度":n,"唯一CIDR":v} for n,v in sorted(histogram.items()))
    pairs = [{"范围":label, **pair(a,b,data[a],data[b])}
             for label,data in (("完整目录",sets),("更具体子集",subsets))
             for a,b in combinations(sets,2)
             if a.startswith("Luori") or a.split()[-1] == b.split()[-1]]
    write_csv(out/"summary.csv",stats)
    write_csv(out/"overlap.csv",pairs)
    write_csv(out/"lengths.csv",lengths)
    report = {"bgp":BGP.name,"watcher":"c55388de8444519b7a7e63f0606905c058f9a34e",
              "sources":SOURCES,"catalogs":stats,"overlap":pairs}
    (out/"results.json").write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
