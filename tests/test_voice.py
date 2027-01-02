import array
import asyncio
import math
import random

from ai_live_interpreter.room import COMMITTED, RETRACTED, Room
from ai_live_interpreter.stt.base import KEY_REFUSED, UNAVAILABLE, Heard, SttError
from ai_live_interpreter.stt.endpoint import RATE, Endpointer
from ai_live_interpreter.voice import Voice

rng = random.Random(1)


def noise(seconds, level=-60.0):
    size = 32768 * 10 ** (level / 20)
    return array.array("h", (round(rng.gauss(0, size)) for _ in range(int(seconds * RATE)))).tobytes()


def speech(seconds, level=-25.0):
    """A tone that swells and fades four times a second, like syllables."""
    size = 32768 * 10 ** (level / 20) * 2
    return array.array("h", (round(size * abs(math.sin(math.pi * 4 * i / RATE)) * math.sin(0.1 * i)) for i in range(int(seconds * RATE)))).tobytes()


def sentences(endpoint, sound, piece=3200):
    """(start, end) in seconds of everything found, and the amount of sound kept."""
    found, kept = [], b""
    for at in range(0, len(sound), piece):
        for f in endpoint.feed(sound[at : at + piece]):
            now = (at + piece) / 2 / RATE
            kept += f.audio
            if f.started:
                found.append([round(now, 1), None])
            if f.ended:
                found[-1][1] = round(now, 1)
    return found, len(kept) / 2 / RATE


def test_finds_sentences_at_any_sensitivity():
    for quiet, loud in ((-70, -25), (-60, -40), (-45, -22), (-90, -60)):
        found, kept = sentences(Endpointer(), noise(2, quiet) + speech(2, loud) + noise(0.3, quiet) + speech(1, loud) + noise(2, quiet)
                                + speech(1, loud) + noise(1, quiet))
        assert len(found) == 2, (quiet, loud, found)
        assert 2.1 <= found[0][0] <= 2.3 and 5.7 <= found[0][1] <= 6.0 and 5 < kept < 6.5


def test_ignores_noise_and_clicks():
    assert sentences(Endpointer(), noise(20, -50) + noise(0.06, -20) + noise(5, -50) + bytes(64000)) == ([], 0)
    assert sentences(Endpointer(), bytes(320000)) == ([], 0)


def test_noise_that_gets_louder_does_not_talk_forever():
    found, _ = sentences(Endpointer(), noise(5, -65) + noise(30, -40))
    assert len(found) <= 1 and (not found or found[0][1] < 12)


def test_long_speech_is_cut():
    found, _ = sentences(Endpointer(), noise(1) + speech(45) + noise(1))
    assert len(found) >= 2 and all(end - start <= 20.5 for start, end in found)


def test_stop_ends_the_sentence():
    endpoint = Endpointer()
    assert endpoint.stop() is None
    endpoint.feed(noise(1) + speech(1))
    assert endpoint.speaking and endpoint.stop().ended and not endpoint.speaking


class FakeProvider:
    """Hears one letter for each 0.1 s. `plan` holds what goes wrong, one entry for each connection."""

    label, needs_audio = "Test", True

    def __init__(self, *plan, answer_after=0.2):
        self.plan, self.answer_after, self.opened, self.closed, self.fed = list(plan), answer_after, [], 0, []

    async def open(self, lang):
        self.opened.append(lang)
        trouble = self.plan.pop(0) if self.plan else None
        if trouble and trouble.startswith("refuse:"):
            raise SttError(trouble[7:])
        return ProviderStream(self, trouble)


class ProviderStream:
    def __init__(self, provider, trouble):
        self.provider, self.trouble, self.heard, self.queue = provider, trouble, 0, asyncio.Queue()

    async def feed(self, pcm):
        self.heard += len(pcm)
        self.provider.fed.append(len(pcm))
        if self.trouble == "break":
            self.queue.put_nowait(SttError(UNAVAILABLE))
        elif self.trouble == "close":
            self.queue.put_nowait(None)
        else:
            self.queue.put_nowait(Heard("x" * (self.heard // 3200), False))

    async def commit(self):
        if self.trouble != "silent":
            length, self.heard = self.heard // 3200, 0
            asyncio.get_running_loop().call_later(self.provider.answer_after, self.queue.put_nowait, Heard("x" * length + ".", True))

    async def events(self):
        while (event := await self.queue.get()) is not None:
            if isinstance(event, Exception):
                raise event
            yield event

    async def close(self):
        self.provider.closed += 1


def setup(provider, lang="en"):
    room, problems = Room(), []
    person = room.join("", lang, 0)
    clock = asyncio.get_running_loop().time

    def heard(segment, text, final):
        room.commit(segment, text, clock()) if final else room.revise(segment, text)

    return room, person, problems, Voice(provider, lang, lambda: room.start(person.id, clock()), heard, problems.append)


async def say(voice, sound):
    for at in range(0, len(sound), 3200):
        voice.audio(sound[at : at + 3200])
        await asyncio.sleep(0.1)


def test_sentences_reach_the_room_in_order(virtual):
    async def go():
        provider = FakeProvider(answer_after=1.5)  # slower than the next sentence starts
        room, _, problems, voice = setup(provider)
        await say(voice, noise(1) + speech(1) + noise(1) + speech(2) + noise(3))
        assert [s.state for s in room.segments] == [COMMITTED] * 2
        assert len(room.segments[0].text) < len(room.segments[1].text) and room.segments[0].level > -40
        assert provider.opened == ["en"] and set(problems) == {None}
        await asyncio.sleep(13)
        assert provider.closed == 1  # nobody has spoken for a while
        await say(voice, speech(1) + noise(3))
        assert provider.opened == ["en", "en"] and room.segments[2].state == COMMITTED
        await voice.close()

    virtual(go())


def test_broken_connection_loses_nothing(virtual):
    async def go():
        for trouble in (["break"], ["close"], ["refuse:" + UNAVAILABLE, "refuse:" + UNAVAILABLE]):
            provider = FakeProvider(*trouble)
            room, _, problems, voice = setup(provider)
            await say(voice, noise(1) + speech(4) + noise(3))
            whole = FakeProvider()
            other, _, _, second = setup(whole)
            sound = noise(1) + speech(4) + noise(3)
            await say(second, sound)
            assert room.segments[0].state == COMMITTED
            assert abs(len(room.segments[0].text) - len(other.segments[0].text)) <= 1
            assert (UNAVAILABLE in problems) == (len(trouble) > 1) and problems[-1] is None
            await voice.close()
            await second.close()

    virtual(go())


def test_no_answer_keeps_the_last_text(virtual):
    async def go():
        provider = FakeProvider("silent")
        room, _, _, voice = setup(provider)
        await say(voice, noise(1) + speech(1) + noise(8) + speech(1) + noise(3))
        assert [s.state for s in room.segments] == [COMMITTED] * 2
        assert not room.segments[0].text.endswith(".") and room.segments[1].text.endswith(".")
        await voice.close()

    virtual(go())


def test_refused_key_stops(virtual):
    async def go():
        provider = FakeProvider("refuse:" + KEY_REFUSED)
        room, _, problems, voice = setup(provider)
        for _ in range(7):
            await say(voice, noise(1) + speech(1) + noise(1))
        assert problems == [KEY_REFUSED] and len(provider.opened) == 1
        assert all(s.state == RETRACTED for s in room.segments[:3])
        await voice.close()
        assert all(s.state == RETRACTED for s in room.segments)

    virtual(go())


def test_language_switch_in_a_sentence(virtual):
    async def go():
        provider = FakeProvider()
        room, person, _, voice = setup(provider)
        await say(voice, noise(1) + speech(1))
        voice.set_lang("ja")
        room.set_lang(person.id, "ja")
        await say(voice, speech(1) + noise(2))
        assert [(s.lang, s.state) for s in room.segments] == [("en", COMMITTED), ("ja", COMMITTED)]
        assert provider.opened == ["en", "ja"] and room.segments[0].text.endswith(".")
        await voice.finish()

    virtual(go())


def test_dead_provider_gives_up_old_sentences(virtual):
    async def go():
        provider = FakeProvider(*["refuse:" + UNAVAILABLE] * 100)
        room, _, _, voice = setup(provider)
        for _ in range(12):
            await say(voice, speech(1) + noise(1))
        assert len(voice._waiting) <= 4 and len(provider.opened) < 12
        await asyncio.sleep(20)
        assert not voice._waiting
        await voice.close()

    virtual(go())


def test_noise_does_not_keep_a_sentence_open(virtual):
    """Loud noise goes on after the words: the sentence ends when no new words arrive."""
    class Recognizer:
        label, needs_audio = "test", True

        async def open(self, lang):
            return Stream()

    class Stream:
        def __init__(self):
            self.answers, self.fed = asyncio.Queue(), 0

        async def feed(self, pcm):
            self.fed += len(pcm) / 2 / RATE
            if self.fed < 12:
                text = "one two three four five six seven eight"[: int(self.fed * 4)]
                self.answers.put_nowait(Heard(text + "." * (int(self.fed * 10) % 2), False))  # only the full stop comes and goes

        async def commit(self):
            self.answers.put_nowait(Heard("one two three four five six seven eight", True))

        async def events(self):
            while True:
                yield await self.answers.get()

        async def close(self): ...

    async def run():
        room, ended = Room(), []
        person, clock = room.join("A", "en", 0), asyncio.get_running_loop().time
        began = clock()
        voice = Voice(Recognizer(), "en", lambda: room.start(person.id, clock()), lambda *a: None, lambda kind: None,
                      lambda segment, quiet: ended.append(clock() - began))
        sound = noise(1) + speech(18)
        for at in range(0, len(sound), 3200):
            voice.audio(sound[at : at + 3200])
            await asyncio.sleep(0.1)
        await voice.close()
        return ended

    first = virtual(run())[0]
    assert 12.5 < first < 15.5  # the last new words come after about 10 s of speech


def test_scripted_speech_stops_at_once_whatever_the_microphone_hears(virtual):
    from ai_live_interpreter.stt.fake import FakeRecognizer

    async def run():
        started = []
        voice = Voice(FakeRecognizer(), "en", lambda: started.append(1), lambda *_: None, lambda _: None)
        voice.audio(noise(1) + speech(1))
        levels, before = len(voice.levels), asyncio.get_running_loop().time()
        await voice.finish()
        return started, levels, asyncio.get_running_loop().time() - before

    started, levels, took = virtual(run())
    assert started == [] and levels == 100 and took < 0.1
