"""The answer of the quick model must turn into a command that parsing understands."""

import pytest

from vibedive.decide import LOCAL
from vibedive.grammar import Grammar
from fakes import desktop_names

G = Grammar(desktop_names({}))


@pytest.mark.parametrize("key", LOCAL)
def test_phrase_is_a_command(key):
    p = G.parse(LOCAL[key][0])
    assert p.cmds and not p.rest and p.cmds[0].op != "click", (LOCAL[key][0], p)


def test_terminal_is_an_app_not_a_conversation():
    for t in ("open the terminal", "open my terminal", "go to the terminal", "switch to the terminal"):
        c = G.parse(t).cmds[0]
        assert c.op == "open" and c.a["kind"] == "app", (t, c)
    for t in ("continue this terminal", "continue in this terminal", "open this terminal"):
        assert G.parse(t).cmds[0].op == "session", t


@pytest.mark.parametrize('mode', ['off', 'typo', None, 'buttons', 'all'])
def test_gemini_request_privacy(mode):
    import asyncio
    import json
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, Mock
    from vibedive.daemon import Daemon
    from vibedive.decide import Decider
    from vibedive.ax import El

    model = Decider('test')
    model.http = SimpleNamespace(post=AsyncMock(return_value=SimpleNamespace(status_code=200, json=lambda: {})))
    app = SimpleNamespace(cfg={'gemini': {'screen': mode}}, decider=model,
                          actor=SimpleNamespace(fresh=AsyncMock(return_value=({}, [El(14, 43, 'PrivateButton', 50, 50, 80, 30)]))),
                          learned=SimpleNamespace(for_model=Mock(return_value=[('PrivateSkill', 'PrivateDescription')])))
    asyncio.run(Daemon._ask_fast(app, {}, 'sample phrase'))
    payload = json.dumps(model.http.post.await_args.kwargs['json'])
    assert 'sample phrase' in payload
    context = mode in ('buttons', 'all')
    for marker in ('PrivateButton', 'PrivateSkill', 'PrivateDescription'):
        assert (marker in payload) == context
    assert app.actor.fresh.await_count == app.learned.for_model.call_count == int(context)
