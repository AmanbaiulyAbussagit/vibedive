"""Check actual targets without touching the user's desktop or depending on installed apps."""
from unittest.mock import patch

import pytest

from vibedive import desk
from vibedive.grammar import Grammar
from vibedive.names import Names


def desktop(path, apps, preferred):
    files = []
    for app in apps:
        p = path / (app + '.desktop')
        title = {'firefox': 'Firefox', 'google-chrome': 'Google Chrome', 'brave-origin': 'Brave'}[app]
        p.write_text(f'[Desktop Entry]\nType=Application\nName={title}\n')
        files.append(str(p))
    with patch('vibedive.names.glob.glob', return_value=files), patch('vibedive.names.default_browser', return_value=preferred):
        return Grammar(Names())


@pytest.mark.parametrize('apps', [('firefox',), ('brave-origin', 'google-chrome', 'firefox'), ('google-chrome', 'firefox', 'brave-origin')])
def test_browser(tmp_path, apps):
    g = desktop(tmp_path, apps, 'firefox')
    def target(phrase):
        p = g.parse(phrase)
        assert not p.rest and len(p.cmds) == 1 and p.cmds[0].op == 'open'
        return p.cmds[0].a
    assert target('Open the browser')['id'] == 'firefox'
    assert target('Open Firefox')['id'] == 'firefox'
    assert target('Open YouTube in Firefox')['browser'] == 'firefox'
    if len(apps) > 1:
        assert target('Open Chrome')['id'] == 'google-chrome'
        assert target('Open Brave')['id'] == 'brave-origin'


def test_layouts_by_name(monkeypatch):
    devices = [{'name': 'laptop', 'layout': 'ruplus,gb,de', 'main': True}, {'name': 'external', 'layout': 'us,ru'}]
    monkeypatch.setattr(desk, 'hj', lambda _: {'keyboards': devices})
    sent = []
    monkeypatch.setattr(desk, 'hypr', lambda command: sent.append(command) or 'ok')
    desk.switch_layout('en')
    desk.switch_layout('ru')
    assert sent == ['switchxkblayout laptop 1', 'switchxkblayout external 0', 'switchxkblayout laptop 0', 'switchxkblayout external 1']
    with pytest.raises(desk.DeskError):
        desk.switch_layout('fr')
    assert len(sent) == 4
    cmd = Grammar(Names()).parse('Switch to German layout').cmds[0]
    assert cmd.op == 'sys' and cmd.a == {'do': 'layout', 'to': 'de'}


def test_no_file_manager_and_local_vim():
    from vibedive.names import HOME
    with patch('vibedive.names.glob.glob', return_value=[]):
        g = Grammar(Names({'vim': 'vim'}, browser='firefox'))
    files = g.parse('Open files').cmds[0]
    assert files.op == 'open' and files.a['kind'] == 'folder' and files.a['id'] == HOME
    query = 'how to save and close a file in vim'
    c = g.parse('Search ' + query).cmds[0]
    assert c.op == 'search' and c.a['q'] == query


@pytest.mark.parametrize('location', ['user', 'system', 'xdg'])
def test_flatpak(tmp_path, monkeypatch, location):
    from vibedive import names
    monkeypatch.setattr(desk, 'HOME', str(tmp_path))
    monkeypatch.setenv('XDG_DATA_HOME', str(tmp_path / 'local'))
    monkeypatch.setenv('XDG_DATA_DIRS', str(tmp_path / 'xdg') + ':relative')
    roots = desk.data_dirs()
    assert roots == [str(tmp_path / 'xdg'), str(tmp_path / '.local/share/flatpak/exports/share'),
                     '/var/lib/flatpak/exports/share']
    roots[-1] = str(tmp_path / 'system')
    monkeypatch.setattr(names, 'data_dirs', lambda: roots)
    monkeypatch.setattr(desk, 'data_dirs', lambda: roots)
    monkeypatch.setattr(names, 'default_browser', lambda: 'org.mozilla.firefox')
    folder = tmp_path / roots[{'user': 1, 'system': 2, 'xdg': 0}[location]] / 'applications'
    folder.mkdir(parents=True)
    for app, title in [('org.mozilla.firefox', 'Firefox'), ('com.google.Chrome', 'Google Chrome')]:
        (folder / f'{app}.desktop').write_text(f'[Desktop Entry]\nType=Application\nName={title}\n')
    g = Grammar(Names())
    for phrase in ('Open the browser', 'Open Firefox', 'Open Chrome'):
        cmd = g.parse(phrase).cmds[0]
        assert cmd.op == 'open' and cmd.a['kind'] == 'app'
        assert cmd.a['id'] == ('com.google.Chrome' if 'Chrome' in phrase else 'org.mozilla.firefox')
    with patch.object(desk, 'dispatch') as sent:
        desk.launch(['gtk-launch', 'org.mozilla.firefox'])
        assert ':'.join(roots) in sent.call_args.args[0]
    hidden = tmp_path / 'local/applications/org.mozilla.firefox.desktop'
    hidden.parent.mkdir(parents=True)
    hidden.write_text('[Desktop Entry]\nType=Application\nHidden=true\n')
    assert not any(t.id == 'org.mozilla.firefox' for t in Names().items)


def test_no_hyprland_session(monkeypatch):
    monkeypatch.delenv('HYPRLAND_INSTANCE_SIGNATURE', raising=False)
    with pytest.raises(OSError, match='Hyprland'), patch.object(desk.socket, 'socket') as connect:
        desk.hypr('clients')
    connect.assert_not_called()
