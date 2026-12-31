from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtWidgets import QApplication

from usagedesk.profiles import COLORS, Profiles, environment
from usagedesk.rules.reading import Snapshot


@pytest.mark.parametrize("provider,key", [('claude','CLAUDE_CONFIG_DIR'),('codex','CODEX_HOME'),
                                          ('antigravity','USERPROFILE'),('grok','GROK_HOME')])
def test_profile_environment(provider, key, tmp_path):
    source = {'OPENAI_API_KEY':'test','PATH':'ok',key:'original'}
    env = environment(provider, tmp_path, source)
    assert env[key] == str(tmp_path) and source[key] == 'original'
    assert 'OPENAI_API_KEY' not in env and env['PATH'] == 'ok'


def make_book(tmp_path):
    pane = SimpleNamespace(directory=tmp_path, changed=Mock(), snapshots={}, errors={})
    vault = Mock()
    vault.load.return_value = None
    return Profiles(pane, vault)


def test_profile_reorder_disable_and_late_delivery(tmp_path):
    b = make_book(tmp_path)
    a = b.new('codex','Work', COLORS[2])
    b.save([a,*b.rows])
    old = b.cancel[a.uid]
    b.update(a, enabled=False)
    assert old.is_set()
    b.complete(SimpleNamespace(key=a.uid,epoch=old),Snapshot(datetime.now(UTC)),None)
    assert not b.values
    with pytest.raises(ValueError):
        b.new('codex',' work ',COLORS[0])
    b.vault.load.return_value = b.vault.save.call_args.args[1]
    assert Profiles(b.pane,b.vault).rows[0] == replace(a,enabled=False)


def test_duplicate_identity_prefers_original(tmp_path):
    b = make_book(tmp_path)
    a = b.new('codex','Work', COLORS[2])
    b.save([a,*b.rows])
    b.pane.snapshots['codex'] = b.values[a.uid] = Snapshot(datetime.now(UTC),identity='same')
    b.deduplicate('codex')
    assert not b.values and b.policies[a.uid].halted


def test_profile_dialog(tmp_path):
    from usagedesk.profile_ui import AccountDialog
    from usagedesk.usage_ui import UsagePane
    app = QApplication.instance() or QApplication([])
    pane = UsagePane(tmp_path,autoload=False)
    pane.timer.stop()
    dialog = AccountDialog(pane)
    assert dialog.tree.topLevelItemCount() == 4
    assert len(dialog.items) == 4
    dialog.close()
    pane.shutdown()
    pane.deleteLater()
    app.processEvents()
