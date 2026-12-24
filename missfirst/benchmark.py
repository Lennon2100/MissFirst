"""Run each measurement in a fresh interpreter. Memory includes the interpreter."""
import csv
import json
import platform
import statistics
import subprocess
import sys
import time

from .config import ROOT, Config, SCENARIOS
from .controller import experiment
from .report import save


def peak_bytes():
    if sys.platform == "win32":
        import ctypes as c
        from ctypes import wintypes

        class Counters(c.Structure):
            _fields_ = [("cb",wintypes.DWORD),("faults",wintypes.DWORD),
                        ("peak",c.c_size_t),("remaining",c.c_size_t*7)]

        state = Counters()
        if not c.windll.psapi.GetProcessMemoryInfo(c.c_void_p(-1),c.byref(state),c.sizeof(state)):
            raise c.WinError()
        return state.peak
    import resource
    value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return value if sys.platform == "darwin" else value*1024


def measure(n):
    start = time.perf_counter()
    cpu = time.process_time()
    rows = experiment(n,Config.seed)
    seconds = time.perf_counter()-start
    cpu_seconds = time.process_time()-cpu
    size = save(Config.output/str(n),rows)
    return dict(rounds=n, samples=n*len(SCENARIOS), seconds=seconds,
                cpu_seconds=cpu_seconds, peak_bytes=peak_bytes(), report_bytes=size)


def benchmark():
    output = Config.output
    output.mkdir(parents=True,exist_ok=True)
    measurements = []
    for n in (10_000,100_000,1_000_000):
        group = []
        for _ in range(3):
            cmd = [sys.executable,"-B","-m","missfirst.benchmark","--worker",str(n)]
            group.append(json.loads(subprocess.check_output(cmd,cwd=ROOT)))
        measurements.extend(group)
        print(n, "median seconds", statistics.median(x["seconds"] for x in group),
              "max peak bytes",max(x["peak_bytes"] for x in group),
              "report bytes",group[0]["report_bytes"],flush=True)
    with (output/"benchmark.csv").open("w",newline="",encoding="utf-8") as f:
        writer = csv.DictWriter(f,fieldnames=measurements[0])
        writer.writeheader()
        writer.writerows(measurements)
    print(platform.platform(),platform.python_version())


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        print(json.dumps(measure(int(sys.argv[2]))))
    else:
        benchmark()
