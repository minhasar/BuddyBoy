"""Checking GitHub Releases for an update, and the (mocked) apply flow.

No test here makes a real network call, downloads anything for real, or
launches the real PowerShell update script - everything that reaches outside
this process is monkeypatched.
"""

import hashlib
import json
import subprocess
import sys

import pytest

from buddy import updater


def release_payload(tag="v1.2.0", zip_name="Buddy-1.2.0-windows.zip", with_checksum=True):
    assets = [{"name": zip_name, "browser_download_url": f"https://example/{zip_name}"}]
    if with_checksum:
        assets.append({"name": f"{zip_name}.sha256",
                       "browser_download_url": f"https://example/{zip_name}.sha256"})
    return {"tag_name": tag, "assets": assets}


# -- version comparison ----------------------------------------------------------------

@pytest.mark.parametrize("text,expected", [
    ("1.2.3", (1, 2, 3)), ("v1.2.3", (1, 2, 3)), ("V2.0", (2, 0)),
    ("1.2.3-beta", (1, 2, 3)), ("nonsense", (0,)),
])
def test_parse_version(text, expected):
    assert updater.parse_version(text) == expected


@pytest.mark.parametrize("a,b,a_is_newer", [
    ("1.0.1", "1.0.0", True), ("1.1.0", "1.0.9", True), ("1.0.10", "1.0.9", True),
    ("1.0.0", "1.0.0", False), ("1.0.0", "1.0.1", False),
])
def test_version_ordering(a, b, a_is_newer):
    assert (updater.parse_version(a) > updater.parse_version(b)) is a_is_newer


# -- fetching the latest release --------------------------------------------------------

def test_latest_release_reads_the_zip_and_its_checksum(monkeypatch):
    digest = "AB" * 32

    def fake_get(url):
        if url.endswith(".sha256"):
            return f"{digest}  Buddy-1.2.0-windows.zip\n".encode()
        return json.dumps(release_payload()).encode()

    monkeypatch.setattr(updater, "_get", fake_get)
    release = updater.latest_release()
    assert release.version == "v1.2.0"
    assert release.zip_name == "Buddy-1.2.0-windows.zip"
    assert release.zip_url == "https://example/Buddy-1.2.0-windows.zip"
    assert release.sha256 == digest.lower()


def test_latest_release_without_a_checksum_is_fine(monkeypatch):
    monkeypatch.setattr(updater, "_get",
                        lambda url: json.dumps(release_payload(with_checksum=False)).encode())
    release = updater.latest_release()
    assert release.sha256 is None


def test_latest_release_requires_a_zip_asset(monkeypatch):
    payload = {"tag_name": "v1.2.0", "assets": [{"name": "notes.txt", "browser_download_url": "x"}]}
    monkeypatch.setattr(updater, "_get", lambda url: json.dumps(payload).encode())
    with pytest.raises(updater.UpdateError, match="no downloadable file"):
        updater.latest_release()


def test_latest_release_requires_a_tag(monkeypatch):
    monkeypatch.setattr(updater, "_get",
                        lambda url: json.dumps({"tag_name": "", "assets": []}).encode())
    with pytest.raises(updater.UpdateError, match="no version tag"):
        updater.latest_release()


def test_broken_checksum_file_is_ignored_not_fatal(monkeypatch):
    def fake_get(url):
        if url.endswith(".sha256"):
            return b"\xff\xfe not valid text"
        return json.dumps(release_payload()).encode()

    monkeypatch.setattr(updater, "_get", fake_get)
    release = updater.latest_release()
    assert release.sha256 is None  # degrades gracefully; still usable


# -- the overall check ----------------------------------------------------------------

def test_check_compares_against_the_running_version(monkeypatch):
    monkeypatch.setattr(updater, "CURRENT_VERSION", "1.0.0")
    monkeypatch.setattr(updater, "latest_release",
                        lambda: updater.Release("1.2.0", "https://x/zip", "zip", None))
    result = updater.check()
    assert result == updater.UpdateCheck("1.0.0", "1.2.0", True, result.release)


def test_check_reports_up_to_date(monkeypatch):
    monkeypatch.setattr(updater, "CURRENT_VERSION", "1.2.0")
    monkeypatch.setattr(updater, "latest_release",
                        lambda: updater.Release("1.2.0", "https://x/zip", "zip", None))
    assert updater.check().available is False


@pytest.mark.parametrize("status,match", [(404, "No published release"), (500, "error 500")])
def test_get_reports_http_errors(monkeypatch, status, match):
    class FakeRequest:
        Status = status
        ResponseBody = b"{}"

        def SetTimeouts(self, *a):
            pass

        def Open(self, *a):
            pass

        def SetRequestHeader(self, *a):
            pass

        def Send(self, *a):
            pass

    import win32com.client

    monkeypatch.setattr(win32com.client, "Dispatch", lambda name: FakeRequest())
    with pytest.raises(updater.UpdateError, match=match):
        updater._get("https://api.github.com/x")


# -- install_dir -------------------------------------------------------------------------

def test_install_dir_needs_a_frozen_build(monkeypatch):
    monkeypatch.setattr(sys, "frozen", False, raising=False)
    with pytest.raises(updater.UpdateError, match="running from source"):
        updater.install_dir()


def test_install_dir_is_the_exes_own_folder(monkeypatch, tmp_path):
    exe = tmp_path / "Buddy" / "Buddy.exe"
    exe.parent.mkdir()
    exe.write_text("")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    assert updater.install_dir() == exe.parent


# -- sha256_of, used when preparing a release --------------------------------------------

def test_sha256_of_matches_hashlib(tmp_path):
    path = tmp_path / "file.bin"
    path.write_bytes(b"some bytes to hash" * 100)
    assert updater.sha256_of(path) == hashlib.sha256(path.read_bytes()).hexdigest()


# -- the update script ------------------------------------------------------------------

def render(install_dir="C:\\Somewhere\\Buddy", zip_url="https://x/zip", sha256="", pid=0,
          log="C:\\log.txt"):
    return updater.SCRIPT.format(install_dir=install_dir, zip_url=zip_url, sha256=sha256,
                                 log=log, pid=pid)


def test_script_fills_in_every_placeholder():
    text = render(install_dir="C:\\Here\\Buddy", zip_url="https://x/z.zip", sha256="deadbeef",
                 pid=4321)
    assert "C:\\Here\\Buddy" in text and "https://x/z.zip" in text
    assert "deadbeef" in text and "4321" in text
    assert "{install_dir}" not in text and "{zip_url}" not in text


def test_script_structure_is_sound():
    text = render()
    assert text.count("try {") == 1
    assert text.count("} catch {") == 1 and text.count("} finally {") == 1
    assert text.count("{") == text.count("}")


def test_script_downloads_verifies_and_swaps():
    text = render()
    assert "Invoke-WebRequest" in text
    assert "Get-FileHash" in text and "checksum did not match" in text
    assert "Expand-Archive" in text
    assert "Rename-Item $dist" in text  # back up the old install...
    assert "Rename-Item $backup" in text  # ...and restore it if the new one fails
    assert "probe.HasExited" in text and "crashed on startup" in text
    assert "Start-Process" in text


def test_start_update_requires_a_frozen_build(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", False, raising=False)
    release = updater.Release("1.2.0", "https://x/zip", "zip", None)
    with pytest.raises(updater.UpdateError):
        updater.start_update(release, tmp_path, 0)


def test_start_update_launches_a_detached_script(monkeypatch, tmp_path):
    exe = tmp_path / "Buddy" / "Buddy.exe"
    exe.parent.mkdir()
    exe.write_text("")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))

    launched = {}

    def fake_popen(args, **kwargs):
        launched["args"] = args
        launched["kwargs"] = kwargs

    monkeypatch.setattr(updater.subprocess, "Popen", fake_popen)
    release = updater.Release("1.2.0", "https://x/z.zip", "z.zip", "abc123")
    updater.start_update(release, tmp_path, 4321)

    assert launched["args"][0] == "powershell.exe"
    script_path = launched["args"][-1]
    assert script_path.endswith(".ps1")
    content = open(script_path, encoding="utf-8").read()
    assert str(exe.parent) in content and "https://x/z.zip" in content and "4321" in content
    flags = launched["kwargs"]["creationflags"]
    assert flags & subprocess.CREATE_NEW_PROCESS_GROUP
    # DETACHED_PROCESS prevents powershell.exe from ever running the script
    # (verified live against the real exe) - it must stay out of this call.
    assert not flags & subprocess.DETACHED_PROCESS
