import asyncio
import selectors

import pytest


class _Jump(selectors.DefaultSelector):
    """Instead of sleeping, moves the loop's clock forward."""

    def select(self, timeout=None):
        events = super().select(0)
        if not events and timeout:
            self.loop.now += timeout
        elif not events and timeout is None:
            raise RuntimeError("nothing will ever happen: the test is stuck")
        return events


class VirtualLoop(asyncio.SelectorEventLoop):
    def __init__(self):
        selector = _Jump()
        selector.loop, self.now = self, 1000.0
        super().__init__(selector)

    def time(self):
        return self.now


@pytest.fixture
def virtual():
    """Runs a coroutine on a clock that jumps, so that waiting costs nothing and times are exact."""

    def run(coroutine):
        with asyncio.Runner(loop_factory=VirtualLoop) as runner:
            return runner.run(coroutine)

    return run
