"""Camera and microphone use, new drives, frozen apps and faulty devices."""

import ctypes
import subprocess
import sys
import textwrap
import time

import pytest

from buddy import phrases
from buddy.conditions import Evaluator
from buddy.models import DeviceProblem, MediaUse, Volume, GB, device_reason
from buddy.monitors import devices, hung, media
from buddy.monitors.volumes import VolumeReader
from buddy.notices import REMOVAL_EXPIRES, NoticeBoard

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
BOOT = 1_000_000.0


def filetime(epoch):
    return int((epoch + 11_644_473_600) * 1e7)


def record(key="C:#Apps#Zoom.exe", packaged=False, start=BOOT + 100, stop=0, device="camera"):
    return media.Record(device, key, packaged, filetime(start), stop)


def uses(*records, running=("zoom.exe",)):
    return media.active_uses(records, BOOT, lambda: set(running))


# -- camera and microphone -----------------------------------------------------------

def test_an_open_record_means_in_use():
    assert uses(record()) == (MediaUse("camera", "Zoom"),)
    assert uses(record(stop=filetime(BOOT + 200))) == ()


def test_leftover_records_are_ignored():
    assert uses(record(start=BOOT - 3600)) == ()  # from before the last boot
    assert uses(record(), running=("other.exe",)) == ()  # the program has gone


@pytest.mark.parametrize("key,name", [
    ("MSTeams_8wekyb3d8bbwe", "Teams"),
    ("Microsoft.WindowsCamera_8wekyb3d8bbwe", "Windows Camera"),
    ("5319275A.WhatsAppDesktop_cv1g1gvanyjgm", "WhatsApp"),
    ("Contoso.VoiceNotes_abc", "Voice Notes"),
])
def test_store_app_names(key, name):
    assert media.app_label(key, True) == name


def test_one_mention_per_app_even_with_two_records():
    twice = (record(), record(key="C:#Other#Zoom.exe"))
    assert len(uses(*twice)) == 1


@windows_only
def test_reading_the_real_records_works():
    records = media.read_records()
    assert all(r.device in ("camera", "microphone") for r in records)


# -- announcing news ----------------------------------------------------------------

MIC = MediaUse("microphone", "Teams")


def test_media_use_is_announced_once_per_session():
    board = NoticeBoard()
    board.media((MIC,), 0)
    notice = board.next(0)
    assert notice.values == {"device": "microphone", "app": "Teams"}
    board.done(notice)
    board.media((MIC,), 5)
    assert board.next(5) is None
    board.media((), 10)
    board.media((MIC,), 60)  # straight back on: no repeat
    assert board.next(60) is None
    board.media((), 70)
    board.media((MIC,), 400)
    assert board.next(400) is not None


def test_unsaid_media_news_is_dropped_when_use_stops_or_app_ignored():
    board = NoticeBoard()
    board.media((MIC,), 0)
    board.media((), 5)
    assert board.next(5) is None
    board.media((MIC,), 1000, ignored=["Teams"])
    assert board.next(1000) is None


def vol(letter, serial=1, label=""):
    return Volume(letter, serial, label, 32 * GB, 20 * GB, True)


def test_only_drives_that_arrive_later_are_news():
    board = NoticeBoard()
    board.drives((vol("C:"),), 0)
    assert board.next(0) is None
    board.drives((vol("C:"), vol("E:", 7, "STICK")), 5)
    notice = board.next(5)
    assert notice.kind == "drive_added" and notice.values["name"] == "E: (STICK)"
    assert "20.0 GB free of 32.0 GB" in phrases.notice_line(notice.kind, notice.values)
    board.done(notice)
    board.drives((vol("C:"),), 10)
    assert board.next(10).kind == "drive_removed"
    assert board.next(10 + REMOVAL_EXPIRES + 1) is None  # stale


def test_swapped_stick_in_the_same_slot_counts_as_new():
    board = NoticeBoard()
    board.drives((vol("E:", 1),), 0)
    board.drives((vol("E:", 2),), 5)
    kinds = set()
    while notice := board.next(5):
        kinds.add(notice.kind)
        board.done(notice)
    assert "drive_added" in kinds


def test_a_drive_gone_before_it_was_mentioned_stays_unmentioned():
    board = NoticeBoard()
    board.drives((), 0)
    board.drives((vol("E:"),), 5)
    board.drives((), 10)
    assert board.next(10) is None


def test_failed_reading_is_not_a_removal():
    board = NoticeBoard()
    board.drives((vol("E:"),), 0)
    board.drives(None, 5)
    assert board.next(5) is None


def test_privacy_news_comes_first():
    board = NoticeBoard()
    board.drives((), 0)
    board.drives((vol("E:"),), 1)
    board.media((MIC,), 2)
    assert board.next(2).kind == "media"


@windows_only
def test_volume_reader_sees_the_system_drive():
    found = {v.letter: v for v in VolumeReader().read()}
    assert found["C:"].total > 0 and not found["C:"].removable


# -- frozen apps and devices as problems ----------------------------------------------

def found(evaluator, settings, snapshot):
    return {c.key: c for c in evaluator.evaluate(snapshot, settings)}


def test_frozen_app_must_stay_stuck(settings, snap):
    evaluator = Evaluator()
    assert found(evaluator, settings, snap(0, frozen=("Excel",))) == {}
    assert found(evaluator, settings, snap(5, frozen=("Excel",))) == {}
    condition = found(evaluator, settings, snap(10, frozen=("Excel", "Word")))["frozen"]
    assert phrases.alert_line(condition, 1) == "Excel is still frozen. Check Task Manager?"
    assert found(evaluator, settings, snap(15, frozen=())) == {}
    assert found(evaluator, settings, snap(20, frozen=("Excel",))) == {}  # counts afresh


def test_frozen_check_can_be_switched_off(settings, snap):
    settings["watch_frozen_apps"] = False
    evaluator = Evaluator()
    for at in (0, 30):
        assert found(evaluator, settings, snap(at, frozen=("Excel",))) == {}


BROKEN = DeviceProblem("USB\\1", "USB Audio", 43)
OTHER = DeviceProblem("PCI\\2", "Card Reader", 28)


def test_faulty_devices_are_one_problem(settings, snap):
    condition = found(Evaluator(), settings, snap(devices=(BROKEN, OTHER)))["device"]
    assert condition.values["ids"] == ["USB\\1", "PCI\\2"]
    line = phrases.alert_line(condition, 0)
    assert "USB Audio" in line and "(and 1 more)" in line
    assert "stopped after reporting a problem" in line


def test_ignored_device_is_not_reported_as_fixed(settings, snap):
    evaluator = Evaluator()
    found(evaluator, settings, snap(devices=(BROKEN,)))
    settings["ignored_devices"] = ["USB\\1"]
    assert found(evaluator, settings, snap(devices=(BROKEN,))) == {}
    assert evaluator.vanished == {"device"}


def test_unreadable_device_list_keeps_the_problem(settings, snap):
    evaluator = Evaluator()
    found(evaluator, settings, snap(devices=(BROKEN,)))
    assert "device" in found(evaluator, settings, snap(devices=None))
    assert found(evaluator, settings, snap(devices=())) == {}
    assert evaluator.vanished == set()  # genuinely fixed


def test_unknown_problem_codes_still_read_well():
    assert device_reason(99) == "showing problem code 99"


@windows_only
def test_device_listing_matches_this_pc():
    ids = devices.present_ids()
    assert len(ids) > 20 and len(set(ids)) == len(ids)
    names = [devices.device_name(devices.node(i)) for i in ids[:15] if devices.node(i)]
    assert any(name != "An unnamed device" for name in names)
    assert all(p.code not in devices.HARMLESS_CODES for p in devices.problems())


FREEZER = textwrap.dedent("""
    import time, tkinter
    window = tkinter.Tk()
    window.title("Buddy freeze test")
    window.geometry("260x60+40+40")
    tkinter.Label(window, text="Freezing on purpose for a test...").pack(pady=16)
    window.update()
    print("ready", flush=True)
    time.sleep(40)  # stops answering Windows, like a hung program
""")


@windows_only
@pytest.mark.skipif("not config.getoption('--live')", reason="shows a window; use --live")
def test_a_really_frozen_window_is_detected():
    child = subprocess.Popen([sys.executable, "-c", FREEZER], stdout=subprocess.PIPE, text=True)
    try:
        assert child.stdout.readline().strip() == "ready"
        user32 = ctypes.WinDLL("user32")
        seen = ()
        for _ in range(30):
            time.sleep(1)
            user32.GetForegroundWindow()
            seen = [title for _pid, title in hung._hung_windows()]
            if "Buddy freeze test" in seen:
                break
        assert "Buddy freeze test" in seen
        assert any("python" in name.lower() for name in hung.hung_apps())
    finally:
        child.kill()
        child.wait()
    assert "Buddy freeze test" not in [title for _pid, title in hung._hung_windows()]
