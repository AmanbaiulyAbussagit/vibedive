"""The English assistant must not show, say or log a single Russian word."""
import re

import pytest
from fakes import Fake

from vibedive.task import Task

CYR = re.compile("[а-яё]", re.I)


@pytest.fixture(autouse=True)
def no_russian(monkeypatch):
    look, context = Fake.look, Task.context

    def look_(self, lines):
        assert not [x for x in look(self, lines) if CYR.search(x)]

    async def context_(self, *a, **kw):
        out = await context(self, *a, **kw)
        assert not CYR.search(out[0])
        return out
    monkeypatch.setattr(Fake, "look", look_)
    monkeypatch.setattr(Task, "context", context_)
