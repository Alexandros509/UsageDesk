import ast
import sys
from graphlib import TopologicalSorter
from pathlib import Path
from runpy import run_path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_internal_imports_are_acyclic():
    graph = TopologicalSorter()
    for path in (ROOT / 'src' / 'usagedesk').glob('*.py'):
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            if isinstance(node, ast.ImportFrom) and node.level == 1:
                deps = [node.module] if node.module else [alias.name for alias in node.names]
                graph.add(path.stem, *(dep.split('.')[0] for dep in deps))
    graph.prepare()


def test_pin_path_survives_version_change(tmp_path):
    promote = run_path(str(ROOT / 'scripts' / 'promote_build.py'))['promote']
    for version in ('0.1.0a34', '0.2.0-alpha.1'):
        bundle = tmp_path / version / 'UsageDesk'
        bundle.mkdir(parents=True)
        (bundle / 'UsageDesk.exe').write_text(version)
        (bundle / '_internal').mkdir()
        (bundle / '_internal' / version).touch()
        exe = promote(tmp_path, version)
        assert exe == tmp_path / 'current' / 'UsageDesk.exe'
        assert exe.read_text() == version
        assert [p.name for p in (exe.parent / '_internal').iterdir()] == [version]
    (exe.parent / '.usagedesk-build').unlink()
    with pytest.raises(ValueError, match='unmanaged'):
        promote(tmp_path, version)
    assert exe.read_text() == version


def test_quota_and_display_rules_keep_platform_imports_out():
    for name in ('display_options', 'quota_view', 'domain', 'formatting', 'quota_rules'):
        source = ROOT / 'src' / 'usagedesk' / (name + '.py')
        for node in ast.walk(ast.parse(source.read_text(encoding='utf-8'))):
            modules = []
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                modules = [node.module or '']
            assert not any(m.startswith(('PySide6', 'win32', 'ctypes', 'httpx')) for m in modules), name


def test_quota_domain_has_no_runtime_adapters():
    path = ROOT / 'src' / 'usagedesk' / 'quota_rules.py'
    for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
        if isinstance(node, ast.ImportFrom):
            assert node.level == 0 and node.module in sys.stdlib_module_names
        elif isinstance(node, ast.Import):
            assert all(item.name.split('.')[0] in sys.stdlib_module_names for item in node.names)
