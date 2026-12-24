"""Reconstruct cumulative address unions from recorded completion counters."""
from bisect import bisect_right
from catalog import union_stats


def trajectory(run):
    base = union_stats(run.history)[1]
    counters = [t for t, _ in run.events]
    if counters and (counters[0] < 0 or counters[-1] > run.packets):
        raise ValueError(f"{run.name}: confirmation outside recorded packet range")
    found = set()
    pos = raw_sum = 0
    for t in sorted(set(run.checkpoints) | {run.packets}):
        if not 0 <= t <= run.packets:
            raise ValueError(f"{run.name}: checkpoint outside recorded packet range")
        stop = bisect_right(counters, t)
        for _, p in run.events[pos:stop]:
            raw_sum += 1 << (128-p[1])
            found.add(p)
        pos = stop
        count, gross = union_stats(found)
        net = union_stats(found | run.history)[1] - base
        recorded = run.checkpoints.get(t, {})
        checks = {"confirmations":pos, "new_ipv6_addresses":net}
        mismatches = [k for k,v in checks.items() if k in recorded and int(recorded[k]) != v]
        yield dict(run=run.name, protocol=run.protocol, method=run.method, packets=t,
                   events=pos, distinct=len(found), outer=count,
                   recorded_events=recorded.get("confirmations"),
                   recorded_new_addresses=recorded.get("new_ipv6_addresses"),
                   raw_sum=raw_sum, duplicate_or_contained=raw_sum-gross,
                   addresses=gross, historical_overlap=gross-net,
                   net_addresses=net, net_1e31=net/10**31,
                   checked_fields=sum(k in recorded for k in checks),
                   differing_fields=",".join(mismatches))


def compare_runs(a,b):
    """Net volumes after removing shared history, exact CIDRs before subtraction."""
    if (a.protocol,a.history_id,a.packets) != (b.protocol,b.history_id,b.packets):
        raise ValueError("endpoints have different protocol, history or cost")
    left, right = ({p for _,p in r.events} for r in (a,b))
    base = union_stats(a.history)[1]
    def net(items):
        return union_stats(a.history | items)[1] - base
    x, y, total = net(left), net(right), net(left | right)
    common = x + y - total
    return dict(protocol=a.protocol, packets=a.packets, run_a=a.name, run_b=b.name,
                shared=common, only_a=x-common, only_b=y-common, union=total,
                address_jaccard=common/total if total else None,
                cidr_jaccard=len(left & right)/len(left | right) if left or right else None)
