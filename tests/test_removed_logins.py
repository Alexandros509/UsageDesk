"""Sign-ins stored by versions up to beta.11 are deleted once, with a notice."""

from PySide6.QtWidgets import QApplication

from usagedesk.credentials import CredentialVault
from usagedesk.display_store import DisplayStore
from usagedesk.usage_adapters import create_usage_service
from usagedesk.usage_ui import UsagePane


def test_old_sign_ins_are_deleted_and_links_stay(tmp_path):
    vault = CredentialVault(tmp_path)
    vault.save('claude', {'access_token': 'old', 'refresh_token': 'old'})
    vault.save('codex', {'cli_link': True, 'cli_path': 'C:/codex.cmd'})
    vault.save('antigravity', {'cli_link': True, 'cli_path': 'C:/agy.exe'})
    (vault.directory / 'grok.dpapi').write_bytes(b'unreadable')
    assert create_usage_service(tmp_path).removed_logins == ['claude', 'grok']
    assert sorted(p.name for p in vault.directory.glob('*.dpapi')) == ['antigravity.dpapi', 'codex.dpapi']
    # The notice returns until it is closed.
    app = QApplication.instance() or QApplication([])
    for expected in (True, False):
        pane = UsagePane(tmp_path, autoload=False)
        assert (pane.notice is not None) is expected
        if pane.notice:
            pane._dismiss_notice()
            assert pane.notice.isHidden()
        pane.shutdown()
        pane.pool.waitForDone()
        pane.deleteLater()
        app.processEvents()


def test_display_settings_forget_grok(tmp_path):
    store = DisplayStore(tmp_path)
    settings = store.settings
    settings.setValue('mode', 'custom')
    settings.setValue('selected', ['grok/account', 'grokbot/weekly'])
    settings.setValue('orbit_order', ['grokbot', 'codex', 'claude', 'antigravity'])
    settings.setValue('orbit_services', ['grokbot'])
    settings.setValue('taskbar_services', ['grokbot', 'codex'])
    options = store.load()
    assert options.mode == 'smart' and options.selected == ()
    assert options.orbit_order == ('codex', 'claude', 'antigravity')
    assert options.orbit_services == ('claude', 'codex', 'antigravity')
    assert options.taskbar_services == ('codex',)
