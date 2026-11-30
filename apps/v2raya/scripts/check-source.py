#!/usr/bin/env python3
"""Fail on incomplete packaging contracts; no runtime mutation or downloads."""
import ast
import json
from pathlib import Path
import re
import struct

p = Path(__file__).resolve().parents[1]


def read_text(path):
    return (p / path).read_text(encoding='utf-8')


fields = dict(line.split('=', 1) for line in read_text('manifest').splitlines() if '=' in line)
assert fields['appname'] == p.name == 'v2raya'
assert fields['platform'] == 'x86'
assert fields['install_dep_apps'] == 'python312'
assert fields['service_port'] == '2017'
assert fields['changelog'].startswith(fields['version'] + ': ')
assert '## ' + fields['version'] in read_text('CHANGELOG.md').splitlines()
entry = json.loads(read_text('app/ui/config'))['.url'][fields['desktop_applaunchname']]
assert entry['port'] == fields['service_port'] and entry['url'] == '/'
privilege = json.loads(read_text('config/privilege'))
assert privilege['defaults']['run-as'] == 'package'
assert privilege['username'] == privilege['groupname'] == 'v2raya'
json.loads(read_text('config/resource'))
for name in ('main','install_init','install_callback','upgrade_init','upgrade_callback',
             'uninstall_init','uninstall_callback','config_init','config_callback'):
    text = read_text('cmd/' + name)
    assert text.startswith('#!/bin/sh\n'), name
    assert b'\r' not in (p / 'cmd' / name).read_bytes(), name
    if name in ('config_init', 'config_callback'):
        assert f'exec "${{0%/*}}/main" {name}' in text.splitlines(), name
    elif name != 'main':
        assert name in text, name
controller_entry = 'exec /var/apps/python312/target/bin/python3.12 -I -B "${0%/*}/control.py" "$@"'
assert controller_entry in read_text('cmd/main').splitlines()
for path in p.rglob('*.py'):
    ast.parse(path.read_text(encoding='utf-8'))

wizards = {}
for path in (p / 'wizard').iterdir():
    document = json.loads(path.read_text(encoding='utf-8'))
    inputs = wizards[path.name] = {}
    for step in document:
        for item in step['items']:
            if 'initValue' in item:
                assert isinstance(item['initValue'], str), path.name
            if item['type'] != 'tips':
                field = item['field']
                assert field not in inputs, (path.name, field)
                inputs[field] = item
assert 'config' in wizards, 'missing wizard/config'
config = wizards['config']
assert set(config) == {
    'wizard_v2raya_reset', 'wizard_v2raya_reset_username',
    'wizard_v2raya_reset_password', 'wizard_v2raya_reset_confirm',
}
assert config['wizard_v2raya_reset']['type'] == 'switch'
assert config['wizard_v2raya_reset']['initValue'] == 'false'
username = config['wizard_v2raya_reset_username']
assert username['type'] == 'text' and username['initValue'] == ''
assert username['required'] is False
username_pattern = r'^[A-Za-z0-9_.@-]{3,64}$'
assert wizards['install']['wizard_v2raya_username']['pattern'] == username_pattern
assert username['pattern'] == '^$|' + username_pattern
for field in ('wizard_v2raya_reset_password', 'wizard_v2raya_reset_confirm'):
    item = config[field]
    assert item['type'] == 'password' and item['initValue'] == '', field
    assert item['required'] is False, field
    assert not {'min', 'max', 'len', 'pattern'} & item.keys(), field  # Backend counts UTF-8 bytes.
for wizard, inputs in wizards.items():
    if wizard != 'config':
        assert not config.keys() & inputs.keys(), wizard

# Confirm the controller calls reset only in the config_callback dispatch branch.
control = ast.parse(read_text('cmd/control.py'))
main = next(node for node in control.body if isinstance(node, ast.FunctionDef) and node.name == 'main')
reset_calls = [node for node in ast.walk(control) if isinstance(node, ast.Call)
               and isinstance(node.func, ast.Name) and node.func.id == 'reset_admin']
config_phase = ast.parse("phase == 'config_callback'", mode='eval').body
branches = [node for node in ast.walk(main) if isinstance(node, ast.If)
            and ast.dump(node.test) == ast.dump(config_phase)]
assert len(reset_calls) == 1 and any(
    reset_calls[0] is node.value for branch in branches for node in branch.body if isinstance(node, ast.Expr)
), 'reset must be dispatched only for config_callback'
for filename, size in [('ICON.PNG',64), ('ICON_256.PNG',256)]:
    data = (p / filename).read_bytes()
    assert data[:8] == b'\x89PNG\r\n\x1a\n'
    assert struct.unpack('>II', data[16:24]) == (size,size)
lock = json.loads((p / 'upstream.lock.json').read_text())
assert len(lock['archive']['sha256']) == 64 and lock['archive']['bytes'] > 0
for name in ('v2raya', 'v2raya_core'):
    assert lock['binaries'][name]['goamd64'] == 'v1'
assert (p / 'app/licenses/v2rayA-AGPL-3.0.txt').is_file()
assert (p / 'THIRD_PARTY_NOTICES.md').is_file()
for directory in ('app','cmd','config'):
    for path in (p / directory).rglob('*'):
        if path.is_file() and path.suffix not in ('.png','.PNG'):
            text = path.read_text(encoding='utf-8')
            assert '\r' not in text, str(path)
            assert not re.search(r'gh-proxy|ghproxy|npmmirror', text), str(path)
print('v2rayA source contracts passed')
