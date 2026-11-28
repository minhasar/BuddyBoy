"""Checking GitHub for updates, and the (mocked) apply flow.

No test here makes a real network call, runs git for real, or launches the
real PowerShell update script - everything that reaches outside this process
is monkeypatched.
"""

import json
import subprocess

import pytest

from buddy import updater


def test_repo_root_defaults_and_overrides(tmp_path):
    assert updater.repo_root("") == updater.DEFAULT_REPO_PATH
    assert updater.repo_root(str(tmp_path)) == tmp_path


def test_is_checkout(tmp_path):
    assert not updater.is_checkout(tmp_path)
    (tmp_path / ".git").mkdir()
    assert not updater.is_checkout(tmp_path)  # no build.ps1 yet
    (tmp_path / "build.ps1").write_text("")
    assert updater.is_checkout(tmp_path)


def test_local_commit_reads_git_head(monkeypatch, tmp_path):
    def fake_run(args, **kwargs):
        assert args[:3] == ["git", "-C", str(tmp_path)]
        assert args[3:] == ["rev-parse", "HEAD"]
        return subprocess.CompletedProcess(args, 0, stdout="abc123\n", stderr="")

    monkeypatch.setattr(updater.subprocess, "run", fake_run)
    assert updater.local_commit(tmp_path) == "abc123"


def test_git_failure_is_explained(monkeypatch, tmp_path):
    def fake_run(args, **kwargs):
        return subprocess.CompletedProcess(args, 1, stdout="", stderr="fatal: not a repo\n")

    monkeypatch.setattr(updater.subprocess, "run", fake_run)
    with pytest.raises(updater.UpdateError, match="not a repo"):
        updater.local_commit(tmp_path)


def test_git_missing_is_explained(monkeypatch, tmp_path):
    def fake_run(args, **kwargs):
        raise FileNotFoundError("git")

    monkeypatch.setattr(updater.subprocess, "run", fake_run)
    with pytest.raises(updater.UpdateError):
        updater.local_commit(tmp_path)


def test_remote_commit_reads_the_sha(monkeypatch):
    monkeypatch.setattr(updater, "_get", lambda url: json.dumps({"sha": "def456"}).encode())
    assert updater.remote_commit() == "def456"


def test_remote_commit_without_a_sha_is_explained(monkeypatch):
    monkeypatch.setattr(updater, "_get", lambda url: b"{}")
    with pytest.raises(updater.UpdateError):
        updater.remote_commit()


def test_check_reports_up_to_date_and_available(monkeypatch, tmp_path):
    (tmp_path / ".git").mkdir()
    (tmp_path / "build.ps1").write_text("")
    monkeypatch.setattr(updater, "local_commit", lambda path: "same")
    monkeypatch.setattr(updater, "remote_commit", lambda: "same")
    result = updater.check(tmp_path)
    assert result == updater.UpdateCheck("same", "same", False)

    monkeypatch.setattr(updater, "remote_commit", lambda: "different")
    result = updater.check(tmp_path)
    assert result.available and result.local == "same" and result.remote == "different"


def test_check_refuses_a_non_checkout(tmp_path):
    with pytest.raises(updater.UpdateError, match="project folder"):
        updater.check(tmp_path)


@pytest.mark.parametrize("status,match", [(404, "doesn't seem to exist"), (500, "error 500")])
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


def test_update_script_renders_valid_looking_powershell(tmp_path):
    text = updater.SCRIPT.format(repo=str(tmp_path), log=str(tmp_path / "update.log"), pid=1234)
    assert str(tmp_path) in text and "1234" in text
    assert "{repo}" not in text and "{pid}" not in text  # every placeholder was filled in
    assert text.count("try {") == 1 and text.count("} catch {") == 1
    assert text.count("} finally {") == 1
    # braces balance, so the script at least isn't obviously malformed
    assert text.count("{") == text.count("}")


def test_update_script_backs_up_before_rebuilding_and_always_tries_to_relaunch(tmp_path):
    text = updater.SCRIPT.format(repo=str(tmp_path), log=str(tmp_path / "update.log"), pid=0)
    assert "Buddy.backup" in text
    assert "Rename-Item $dist" in text  # back up the old build...
    assert "Rename-Item $backup" in text  # ...and restore it if the new one fails
    assert "Start-Process" in text and 'Test-Path "$dist\\Buddy.exe"' in text


def test_update_script_verifies_the_build_actually_runs(tmp_path):
    """A "successful" PyInstaller build can still bundle a module that fails
    to import, producing an exe that crashes the instant it starts - proven
    by a real rehearsal, not assumed. The script must launch the new build
    and check it survives before trusting it."""
    text = updater.SCRIPT.format(repo=str(tmp_path), log=str(tmp_path / "update.log"), pid=0)
    assert "probe.HasExited" in text and "crashed on startup" in text
    assert "Stop-Process -Id $probe.Id" in text


def test_start_update_launches_a_detached_script(monkeypatch, tmp_path):
    launched = {}

    def fake_popen(args, **kwargs):
        launched["args"] = args
        launched["kwargs"] = kwargs

    monkeypatch.setattr(updater.subprocess, "Popen", fake_popen)
    updater.start_update(tmp_path, tmp_path, 4321)
    assert launched["args"][0] == "powershell.exe"
    script_path = launched["args"][-1]
    assert script_path.endswith(".ps1")
    content = open(script_path, encoding="utf-8").read()
    assert str(tmp_path) in content and "4321" in content
    assert launched["kwargs"]["creationflags"] & subprocess.DETACHED_PROCESS
