"""`--check`: print what Buddy can measure on this PC. Reads only."""

from __future__ import annotations

import time

import psutil

from buddy import config
from buddy.conditions import Evaluator
from buddy.models import Snapshot, device_reason, fmt_duration, fmt_size
from buddy.mood import wellness_score
from buddy.monitors import battery, devices, hung, media, processes, recycle, system
from buddy.monitors.temperature import TemperatureReader
from buddy.monitors.volumes import VolumeReader
from buddy.notices import drive_name
from buddy.winutil import fullscreen


def run_check() -> int:
    import pythoncom

    pythoncom.CoInitialize()
    settings = config.Store.load().settings
    work_dir = config.data_dir()

    system.prime_cpu()
    time.sleep(1)
    cpu = system.cpu_percent()
    ram, used, total = system.memory()
    drives = system.drives(settings["include_removable_drives"])
    bin_info = recycle.query()
    power = battery.level()
    health = battery.health(work_dir) if power else None
    if power:
        power = battery.Battery(power.percent, power.plugged, power.charging, health)
    temperature = TemperatureReader(settings["lhm_web_port"]).read()
    top_app = processes.biggest_app()
    snap = Snapshot(
        monotonic=time.monotonic(), cpu=cpu, ram=ram, ram_used=used, ram_total=total,
        drives=drives, battery=power, recycle=bin_info, temperature=temperature,
        uptime=system.uptime_seconds(), online=system.online(), idle=system.idle_seconds(),
        top_app=top_app,
    )

    print(f"CPU          {cpu:.0f}%")
    print(f"Memory       {ram:.0f}%  ({fmt_size(used)} of {fmt_size(total)})")
    for drive in drives:
        print(f"Drive {drive.name}     {fmt_size(drive.free)} free of {fmt_size(drive.total)} "
              f"({drive.free_percent:.1f}%)")
    if power is None:
        print("Battery      none detected")
    else:
        print(f"Battery      {power.percent:.0f}%, plugged={power.plugged}, "
              f"charging={power.charging}")
        if health:
            print(f"Health       {health.percent:.0f}% ({health.full_mwh} of {health.design_mwh} "
                  f"mWh), cycles: {health.cycles or 'not reported'}")
        else:
            print("Health       not reported by this battery")
    if bin_info:
        print(f"Recycle Bin  {fmt_size(bin_info.size)}, {bin_info.items} items")
    else:
        print("Recycle Bin  could not be read")
    if temperature:
        print(f"Temperature  {temperature.celsius:.0f} C from {temperature.source}")
    else:
        print("Temperature  not available (see README: run LibreHardwareMonitor)")
    print(f"Uptime       {fmt_duration(snap.uptime)}")
    print(f"Network      {snap.online}")
    print(f"Full screen  {fullscreen.is_busy()}")
    busiest = processes.find("cpu")
    print(f"Busiest app  {busiest.name}, {busiest.share}% of the CPU" if busiest
          else "Busiest app  no single app stands out")
    if top_app:
        print(f"Biggest app  {top_app.name}, {fmt_size(top_app.size)} of memory")

    uses = media.current(psutil.boot_time())
    print("Camera/mic   " + (", ".join(f"{u.device}: {u.app}" for u in uses) or "not in use"))
    print("Frozen apps  " + (", ".join(hung.hung_apps()) or "none"))
    broken = devices.problems()
    print("Devices      " + ("all working" if not broken else f"{len(broken)} not working"))
    for device in broken:
        print(f"  {device.name}: {device_reason(device.code)}")
    print("Drives in    " + ", ".join(drive_name(v) for v in VolumeReader().read()))

    # CPU needs a sustained reading, so it never shows up in a single check.
    conditions = Evaluator().evaluate(snap, settings)
    print(f"Wellness     {wellness_score(snap, conditions)}/100")
    for condition in conditions:
        level = "CRITICAL" if condition.severity == 2 else "warning"
        print(f"  {level}: {condition.label}")
    return 0
