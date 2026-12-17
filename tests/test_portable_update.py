"""Release channels, untrusted downloads and the explicit install boundary."""
import hashlib
from dataclasses import replace
from threading import Event

import httpx
import pytest

from usagedesk.adapters import portable
from usagedesk.adapters.github import check_latest_release
from usagedesk.preferences import AppPreferences
from usagedesk.rules.versioning import parse_version_key, select_release


def test_channel_selection_never_downgrades():
    options = [{"tag_name": "v0.3.0-beta.3", "prerelease": True}, {"tag_name": "v0.2.1"}]
    current = parse_version_key("0.2.0")
    assert select_release(current, options, include_prereleases=True).version == "0.3.0-beta.3"
    assert select_release(current, options, include_prereleases=False).version == "0.2.1"
    assert not select_release(parse_version_key("0.4.0"), options, include_prereleases=True)


def test_update_settings_round_trip():
    defaults = AppPreferences()
    assert defaults.update_startup and defaults.update_daily and not defaults.update_download
    prefs = replace(defaults, update_startup=False, update_beta=False, update_download=True)
    assert AppPreferences.from_dict(prefs.to_dict()) == prefs
    assert not AppPreferences.from_dict({"update_download": "false"}).update_download


def test_failed_check_is_distinct_from_up_to_date():
    def client(**kw):
        return httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(403)), **kw)

    with pytest.raises(httpx.HTTPStatusError):
        check_latest_release("0.2.0", client_factory=client, strict=True)


@pytest.mark.parametrize("url", ["http://github.com/x", "https://github.com.example.org/x",
                                 "https://user@github.com/x", "https://github.com:9443/x"])
def test_redirects_reject_untrusted_hosts(url):
    with pytest.raises(ValueError):
        portable.validate_request(httpx.Request("GET", url))


@pytest.mark.parametrize("target", ["../bad", "0.1.0", "0.2.0-beta.4", "9.9.9+other", "v9.0.0"])
def test_refuse_unsafe_targets(target):
    with pytest.raises(ValueError):
        portable.validate_target(target)


@pytest.mark.parametrize("case", ["valid", "tamper", "bad-signature", "oversize", "cancel"])
def test_staging_requires_verified_metadata_and_archive(tmp_path, monkeypatch, case):
    version = "9.0.0"
    archive = b"portable package"
    requests = []
    phases = []
    progress = []
    stop = Event()
    if case == "cancel":
        stop.set()
    (tmp_path / portable.HELPER).write_bytes(b"fixture")
    monkeypatch.setattr(portable.sys, "executable", str(tmp_path / "UsageDesk.exe"))

    def verify(args, **kwargs):
        phases.append(args[1])
        if case == "bad-signature":
            raise ValueError("signature rejected")

    monkeypatch.setattr(portable.subprocess, "run", verify)

    def respond(request):
        path = request.url.path
        requests.append(path)
        if path.endswith("/update.json"):
            return httpx.Response(200, json={"product": "UsageDesk-windows-x64", "version": version,
                "size": len(archive), "sha256": hashlib.sha256(archive).hexdigest()})
        if path.endswith(".sig"):
            return httpx.Response(200, content=b"sig")
        return httpx.Response(200, content={"tamper": b"x"*len(archive),
                                          "oversize": archive+b"x"}.get(case, archive))

    def client(**kwargs):
        return httpx.Client(transport=httpx.MockTransport(respond), **kwargs)

    def prepare():
        return portable.prepare(tmp_path, version, stop, lambda *v: progress.append(v),
                                client_factory=client)

    if case == "valid":
        result = prepare()
        assert (result / "package.zip").read_bytes() == archive
        assert phases == ["manifest", "verify"]
        assert progress[-1] == (len(archive), len(archive))
        assert prepare() == result
        assert sum(p.endswith(".zip") for p in requests) == 1
        assert phases[-2:] == ["manifest", "verify"]
    else:
        with pytest.raises((ValueError, InterruptedError)):
            prepare()
        assert not list((tmp_path / "updates").iterdir())
        if case == "bad-signature":
            assert not any(p.endswith(".zip") for p in requests)


def test_ready_update_requires_explicit_action(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication, QMessageBox

    from usagedesk.rules.versioning import UpdateInfo
    from usagedesk.storage import ConfigStore
    from usagedesk.ui import MainWindow

    app = QApplication.instance() or QApplication([])
    widget = MainWindow(ConfigStore(tmp_path), tray_enabled=False)
    try:
        panel = widget.language_page.updates
        monkeypatch.setattr(portable, "supported", lambda: True)
        monkeypatch.setattr(portable, "launch", lambda *args: pytest.fail("unexpected install"))
        panel.controls["update_daily"].setChecked(False)
        widget.data_page.save()
        assert not widget.pref_store.load().update_daily
        panel.checked(UpdateInfo("9.0.0", "", "<b>test</b>"), None)
        assert panel.notes.toPlainText() == "<b>test</b>"
        panel.downloaded(tmp_path / "stage", None)
        panel.defer()
        assert panel.stage is not None and not widget.quitting
        monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.No)
        panel.act()
        assert not widget.quitting
    finally:
        widget.quitting = True
        widget.bar.compact.shutdown()
        widget.bar.dock.remove()
        widget.hotkeys.close()
        widget.usage.shutdown()
        widget.pool.waitForDone()
        widget.deleteLater()
        app.processEvents()
