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
    vault.save('grok', {'cli_link': True})  # beta.11 read the CLI's token file through this.
    (vault.directory / 'grokbot.dpapi').write_bytes(b'unreadable')
    assert create_usage_service(tmp_path).removed_logins == ['claude', 'grok', 'grokbot']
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


def load(tmp_path, **values):
    store = DisplayStore(tmp_path)
    for key, value in values.items():
        store.settings.setValue(key, value)
    return store.load()


def test_display_settings_of_grok_bot_move_to_grok(tmp_path):
    options = load(tmp_path, mode='custom', selected=['grok/account', 'grokbot/weekly', 'codex/five_hour'],
                   focus_key='grokbot:account', orbit_order=['grokbot', 'codex', 'claude', 'antigravity'],
                   orbit_services=['grokbot'], taskbar_services=['grokbot', 'codex'],
                   periods=['classic/grokbot/2'])
    assert options.mode == 'custom' and options.selected == ('grok/account', 'codex/five_hour')
    assert options.focus_key == 'grok:account' and options.mask('classic', 'grok') == 2
    assert options.orbit_order == ('grok', 'codex', 'claude', 'antigravity')
    assert options.orbit_services == ('grok',) and options.taskbar_services == ('grok', 'codex')


def test_display_settings_of_beta_12_get_grok_back(tmp_path):
    options = load(tmp_path, orbit_order=['codex', 'claude', 'antigravity'], orbit_services=['codex'])
    assert options.orbit_order == ('codex', 'claude', 'antigravity', 'grok')
    assert options.orbit_services == ('codex', 'grok')
