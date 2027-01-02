import asyncio

from ai_live_interpreter import scheduler
from ai_live_interpreter.scheduler import LineTranslator, Load
from ai_live_interpreter.translate.base import KEY_REFUSED, UNAVAILABLE, TranslateError


class Slow:
    """Takes `delay` for each of two pieces and remembers every call."""

    def __init__(self, delay=0.3, errors=()):
        self.delay, self.errors, self.calls, self.running, self.most = delay, list(errors), [], 0, 0

    async def translate(self, job):
        self.calls.append((round(asyncio.get_running_loop().time() - 1000, 2), job.text, job.final))
        self.running += 1
        self.most = max(self.most, self.running)
        try:
            await asyncio.sleep(self.delay)
            if self.errors:
                raise self.errors.pop(0)
            yield job.text[:2]
            await asyncio.sleep(self.delay)
            yield job.text[2:]
        finally:
            self.running -= 1


def line(translator, load=None, source="en", target="ja"):
    shown, problems = [], []
    made = LineTranslator(translator, source, target, [], lambda *a: shown.append(a), load or Load(), problems.append)
    return made, shown, problems


def test_newest_text_wins_and_first_version_streams(virtual):
    async def go():
        slow = Slow()
        made, shown, _ = line(slow)
        for rev, text in enumerate(["a b", "a b c", "a b c d", "a b c d e"], 1):
            made.update(rev, text, False)
            await asyncio.sleep(0.25)
        await asyncio.sleep(0.85)
        made.update(5, "a b c d e.", True)
        await made.task
        assert slow.calls == [(0, "a b", False), (0.6, "a b c d", False), (1.2, "a b c d e", False), (1.85, "a b c d e.", True)]
        assert slow.most == 1
        assert shown == [(1, "a", False, False), (1, "a b", False, False), (3, "a b c d", False, False), (4, "a b c d e", False, False),
                         (5, "a b c d e.", True, False)]

    virtual(go())


def test_final_cancels_an_unfinished_call(virtual):
    async def go():
        slow = Slow(2)
        load = Load()
        made, shown, _ = line(slow, load)
        made.update(1, "one two", False)
        await asyncio.sleep(0.5)
        made.update(2, "one two three", True)
        await asyncio.sleep(0.01)
        assert slow.running == 1 and load.unfinished == 0 and slow.calls[-1] == (0.5, "one two three", True)
        await made.task
        assert shown[-1] == (2, "one two three", True, False)

    virtual(go())


def test_final_is_tried_again_and_then_shown_untranslated(virtual):
    async def go():
        made, shown, problems = line(Slow(errors=[TranslateError(UNAVAILABLE), ValueError("secret text")]))
        made.update(1, "x", True)
        await made.task
        assert shown[-1] == (1, "x", True, False) and problems == [UNAVAILABLE, UNAVAILABLE, None]
        slow = Slow(errors=[TranslateError(UNAVAILABLE)] * 9)
        made, shown, _ = line(slow)
        made.update(1, "x", True)
        await made.task
        assert shown == [(1, "", True, True)] and len(slow.calls) == 3
        slow = Slow(errors=[TranslateError(KEY_REFUSED)] * 9)
        made, shown, _ = line(slow)
        made.update(1, "x", True)
        await made.task
        assert len(slow.calls) == 1

    virtual(go())


def test_unfinished_text_waits_under_load_but_final_does_not(virtual):
    async def go():
        slow, load = Slow(), Load(scheduler.MAX_UNFINISHED_CALLS)
        made, shown, _ = line(slow, load)
        made.update(1, "one two", False)
        await asyncio.sleep(3)
        assert slow.calls == []
        made.update(2, "one two three", True)
        await made.task
        assert [c[1:] for c in slow.calls] == [("one two three", True)]

    virtual(go())


def test_hanging_call_and_stop(virtual):
    async def go():
        slow, load = Slow(1e6), Load()
        made, shown, _ = line(slow, load)
        made.update(1, "one two", False)
        await asyncio.sleep(1)
        made.stop()
        await asyncio.gather(made.task, return_exceptions=True)
        await asyncio.sleep(0)
        assert slow.running == 0 and load.unfinished == 0
        made, shown, _ = line(slow)
        made.update(1, "x", True)
        await asyncio.wait_for(made.task, 60)
        assert shown == [(1, "", True, True)]

    virtual(go())


def test_chinese_is_traditional_and_short_guesses_wait(virtual):
    async def go():
        slow = Slow()
        made, shown, _ = line(slow, source="ja", target="zh-TW")
        made.update(1, "え、", False)
        await asyncio.sleep(1)
        assert slow.calls == []
        made.update(2, "这里开会", True)
        await made.task
        assert shown[-1][1] == "這裡開會" and all("这" not in s[1] for s in shown)

    virtual(go())
