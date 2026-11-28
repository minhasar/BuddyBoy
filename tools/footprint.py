"""Measure a running Buddy's CPU and memory use.

    python tools/footprint.py <pid> [--seconds 60] [--warmup 20]
"""

import argparse
import time

import psutil


def family(pid: int) -> list[psutil.Process]:
    root = psutil.Process(pid)
    return [root, *root.children(recursive=True)]


def cpu_seconds(processes) -> float:
    total = 0.0
    for process in processes:
        times = process.cpu_times()
        total += times.user + times.system
    return total


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("pid", type=int)
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--warmup", type=int, default=20)
    args = parser.parse_args()
    time.sleep(args.warmup)
    processes = family(args.pid)
    start_cpu, start = cpu_seconds(processes), time.monotonic()
    time.sleep(args.seconds)
    core = 100 * (cpu_seconds(processes) - start_cpu) / (time.monotonic() - start)
    working = private = 0
    for process in processes:
        info = process.memory_full_info()
        working += info.rss
        private += info.uss
        print(f"  {process.name():16} working set {info.rss / 2**20:6.1f} MB   "
              f"private working set {info.uss / 2**20:6.1f} MB   threads {process.num_threads()}")
    cores = psutil.cpu_count()
    print(f"CPU: {core:.2f}% of one core = {core / cores:.3f}% of this {cores}-thread machine")
    print(f"Memory: working set {working / 2**20:.1f} MB, private working set "
          f"{private / 2**20:.1f} MB (Task Manager's 'Memory' column)")


if __name__ == "__main__":
    main()
