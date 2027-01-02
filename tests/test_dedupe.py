import asyncio
import math
import random

import pytest

from ai_live_interpreter.dedupe import Crosstalk
from ai_live_interpreter.languages import language_of, other_language
from ai_live_interpreter.pipeline import Pipeline
from ai_live_interpreter.room import COMMITTED, RETRACTED, Room
from ai_live_interpreter.server import PhoneClock
from ai_live_interpreter.stt.base import Heard
from ai_live_interpreter.translate.fake import FakeTranslator


def voice(seed, seconds):
    """Loudness of speech for every 20 ms: syllables of different length and strength, with small gaps."""
    rng, levels = random.Random(seed), []
    while len(levels) < seconds * 50:
        long, top = rng.randint(4, 14), rng.uniform(-34, -20)
        levels += [top - 18 * abs(2 * i / long - 1) ** 2 for i in range(long)] + [-60] * rng.randint(0, 5)
    return levels[: int(seconds * 50)]


def mix(*sounds):
    return [10 * math.log10(sum(10 ** (x / 10) for x in step) + 1e-6) for step in zip(*sounds, strict=True)]


def fainter(levels, by):
    return [x - by for x in levels]


def table(a, b, late=0.0):
    """Both phones hear `a` and `b` from second 10 on, as one sentence each."""
    talk = Crosstalk()
    for id_, phone, levels, delay in (("s1", "A", a, 0.0), ("s2", "B", b, late)):
        talk.hear(phone, 10 + delay, [-60] * 50)
        talk.start(id_, phone, 10 + delay)
        talk.hear(phone, 10 + delay + len(levels) / 50, levels)
        talk.end(id_, 10 + delay + len(levels) / 50)
    return talk


@pytest.mark.parametrize("by, late", [(8, 0), (15, 0.3), (15, -0.3), (22, 0.5)])
def test_a_copy_is_dropped(by, late):
    for first, second in (("s1", "s2"), ("s2", "s1")):  # whichever is ready first
        sound = voice(1, 4)
        talk = table(sound, mix(fainter(sound, by), [-55] * 200), late)
        for id_ in ("s1", "s2"):
            talk.talks[id_].text = id_
        answers = {first: talk.settle(first)}
        answers[second] = talk.settle(second)
        assert answers == {"s1": False, "s2": True}


def test_two_people_at_once_both_stay():
    for seed in range(20):
        one, two = voice(seed, 5), voice(seed + 100, 5)
        talk = table(mix(one, fainter(two, 12)), mix(two, fainter(one, 12)))
        assert not talk.hidden("s1") or not talk.hidden("s2")
        assert not talk.settle("s1") and not talk.settle("s2"), seed


def test_an_answer_right_after_the_other_person_is_kept():
    question, answer = voice(1, 2), voice(2, 2)
    quiet = [-60] * 100
    talk = table(mix(question + quiet, quiet + fainter(answer, 12)), mix(fainter(question, 12) + quiet, quiet + answer))
    talk.hidden("s1")
    assert not talk.settle("s2")


def test_a_copy_stays_if_the_nearer_phone_understood_nothing():
    sound = voice(1, 3)
    talk = table(sound, fainter(sound, 12))
    assert talk.hidden("s2") and not talk.settle("s2")
    talk = table(sound, fainter(sound, 12))
    talk.nothing("s1")
    assert not talk.settle("s2")


def test_a_copy_that_was_faster_is_found_later():
    sound = voice(3, 3)
    talk = Crosstalk()
    talk.hear("B", 13, fainter(sound, 12)), talk.start("s1", "B", 10), talk.end("s1", 13)
    assert not talk.settle("s1")
    talk.hear("A", 13, sound), talk.start("s2", "A", 10), talk.end("s2", 13)
    assert not talk.settle("s2") and talk.overheard_after_all("s2") == ["s1"] and talk.overheard_after_all("s2") == []


def test_wrong_language_loses_even_at_the_same_level():
    sound = voice(1, 3)
    talk = table(sound, sound)
    talk.hidden("s1")
    assert talk.settle("s2", wrong_language=True)
    talk = Crosstalk()
    talk.hear("A", 13, sound), talk.start("s1", "A", 10), talk.end("s1", 13)
    assert not talk.settle("s1", wrong_language=True) and talk.alone("s1")  # nobody else: the person means it


@pytest.mark.parametrize("text, lang, other", [
    ("這個會議幾點開始", "en", True), ("Let's meet at three", "en", False), ("내일 만나요", "de", True), ("OK 好", "en", False),
    ("Let's meet at three", "zh-TW", True), ("我用 iPhone 開會", "zh-TW", False), ("OK", "zh-TW", False), ("明日の会議です", "zh-TW", True),
    ("這個會議幾點開始", "ja", True), ("東京都", "ja", False), ("明日の会議です", "ja", False), ("Google Cloud Platform です", "ja", False),
    ("How are you？", "zh-TW", True), ("3:30", "ja", False), ("內일 만나요 내일", "ko", False), ("", "en", False),
    ("這個是透過 QuickTunnel 來進行填通訊。", "en", True), ("這個是透過 QuickTunnel", "en", True), ("QuickTunnel を使います", "zh-TW", True),
    ("這個是透過 QuickTunnel 來進行穿隧通訊。", "zh-TW", False), ("QuickTunnel を使います", "ja", False), ("QuickTunnel 써요", "ko", False),
    ("¿Cómo estás?", "en", True), ("¿Cómo estás?", "es", False), ("How are you?", "es", True), ("How are you?", "en", False),
    ("Gracias.", "en", True), ("Sorry!", "de", False), ("OK", "es", False), ("Wie geht es dir?", "en", True),
    ("Ich habe das Meeting gecancelt.", "de", False), ("El software de Google Meet no funciona", "es", False),
    ("Meeting-nya di-cancel aja", "id", False), ("Anh gửi file qua email nhé", "vi", False), ("Terima kasih", "en", True),
    ("Cảm ơn", "de", True), ("Samson Chen", "de", False), ("Microsoft Teams", "es", False), ("Good morning", "de", True),
    ("I want to go to 台北", "en", False), ("用QuickTunnel來開會", "ja", True),
])
def test_other_language(text, lang, other):
    assert other_language(text, lang) is other


def test_phone_clock():
    clock = PhoneClock()
    assert abs(clock.ours(1000, 501.05) - 501.05) < 0.001
    assert abs(clock.ours(1100, 501.12) - 501.12) < 0.001  # a quicker one: a better guess
    assert abs(clock.ours(1200, 503.5) - 501.22) < 0.001  # held up for 2 s on the way
    assert abs(clock.ours(5, 600) - 600) < 0.001  # the phone's page was loaded again


def test_from_sound_to_screens(virtual):
    """Two phones, Chinese and English, hear one Chinese speaker."""
    import array

    def sound(by):
        rng, samples = random.Random(4), array.array("h")
        for level in [-60] * 50 + voice(4, 4) + [-60] * 100:
            size = 32768 * 10 ** ((level - by if level > -60 else level) / 20)
            samples.extend(max(-32768, min(32767, round(rng.gauss(0, size)))) for _ in range(320))
        return samples.tobytes()

    class Recognizer:
        label, needs_audio = "test", True

        async def open(self, lang):
            return Stream(lang)

    class Stream:
        def __init__(self, lang):
            self.fed, self.answers, self.text = 0, asyncio.Queue(), "我們明天三點開會" if lang == "zh-TW" else "Women mean Tianshan dien"

        async def feed(self, pcm):
            self.fed += 1
            self.answers.put_nowait(Heard(self.text[: 2 + self.fed // 8], False))

        async def commit(self):
            self.answers.put_nowait(Heard(self.text, True))

        async def events(self):
            while True:
                yield await self.answers.get()

        async def close(self): ...

    class Screens:
        def __init__(self):
            self.shown = []

        def segment(self, segment, lang):
            self.shown.append((segment.speaker["id"], segment.state))

        def people(self): ...
        def notice(self, person_id, code): ...
        def status(self): ...

    async def run():
        room, screens = Room(), Screens()
        pipeline = Pipeline(room, Recognizer(), FakeTranslator(0.01), screens)
        mei, ann = room.join("Mei", "zh-TW", 0), room.join("Ann", "en", 0)
        pipeline.set_mute(mei, False), pipeline.set_mute(ann, False)
        near, far = sound(0), sound(14)
        for i, at in enumerate(range(0, len(near), 3200)):
            pipeline.audio(ann, far[at : at + 3200], i / 10), pipeline.audio(mei, near[at : at + 3200], i / 10)
            await asyncio.sleep(0.1)
        await asyncio.sleep(1)
        states = [(s.speaker["name"], s.state) for s in room.segments]
        english = [v["text"] for s in room.segments if (v := room.view(s, ann)) and v["state"] == COMMITTED]
        await pipeline.close()
        return states, english, screens.shown

    states, english, shown = virtual(run())
    assert sorted(states) == [("Ann", RETRACTED), ("Mei", COMMITTED)]
    assert english == ["[zh-TW→en] 我們明天三點開會"]
    assert ("p2", "open") not in shown  # Ann's copy was never on a screen


def test_normal_levels_are_learned_and_forgotten_with_the_microphone():
    """B's microphone is so sensitive that A's own words are as loud there."""
    sound, talk = voice(1, 4), Crosstalk()
    for n in range(3):
        for phone, louder in (("A", 0), ("B", 12)):
            at = 100 * n + (50 if phone == "B" else 0)
            talk.hear(phone, at + 4, [x + louder for x in voice(n + 5, 4)])
            talk.start(f"{phone}{n}", phone, at), talk.end(f"{phone}{n}", at + 4)
            assert not talk.settle(f"{phone}{n}")
    for phone in "AB":
        talk.hear(phone, 1004, sound), talk.start(phone, phone, 1000), talk.end(phone, 1004)
    talk.hidden("A")
    assert talk.settle("B")
    talk.other_microphone("B")
    assert not talk.settle("B")


def speakerphone(virtual, loud_partials, loud_final, own_final="今天天氣很冷", own_faster=True):
    """Somebody speaks Chinese to a phone, but the English device nearby has a much better microphone."""
    from types import SimpleNamespace

    class Screens:
        def __init__(self): self.told = []
        def segment(self, segment, lang): ...
        def people(self): ...
        def notice(self, person_id, code): self.told.append(code)
        def status(self): ...

    async def run():
        room, screens = Room(), Screens()
        pipeline = Pipeline(room, SimpleNamespace(label="test", needs_audio=True), FakeTranslator(0.01), screens)
        samson, kate = room.join("Samson", "zh-TW", 0), room.join("Kate", "en", 0)
        sound, talk = voice(1, 3), pipeline.crosstalk
        talk.hear(kate.id, 13, sound), talk.hear(samson.id, 13, fainter(sound, 10))
        pipeline._at = {samson.id: 10.2, kate.id: 10.2}
        loud, own = pipeline._start(kate), pipeline._start(samson)
        talk.end(loud.id, 13), talk.end(own.id, 13)
        for text in loud_partials:
            pipeline._heard(loud, text, False)
        finals = [(own, own_final), (loud, loud_final)]
        for segment, text in finals if own_faster else finals[::-1]:
            pipeline._heard(segment, text, True)
        await asyncio.sleep(1)
        result = {s.phone["name"]: s.state for s in room.segments}, room.view(own, kate), screens.told
        await pipeline.close()
        return result

    return virtual(run())


@pytest.mark.parametrize("own_faster", [True, False])
@pytest.mark.parametrize("partials", [[], ["Jintian"], ["Jintian", "今天天氣"]])
def test_louder_device_in_another_language_does_not_take_the_words(virtual, partials, own_faster):
    states, english, told = speakerphone(virtual, partials, "今天天氣很冷。", own_faster=own_faster)
    assert states == {"Samson": COMMITTED, "Kate": RETRACTED} and told == []
    assert english["text"] == "[zh-TW→en] 今天天氣很冷"


def test_chinese_with_a_long_english_name_stays_with_the_speaker(virtual):
    said = "這個是透過 QuickTunnel 來進行通訊"
    states, english, _ = speakerphone(virtual, ["這個是透過", said], said + "。", own_final=said + "。")
    assert states == {"Samson": COMMITTED, "Kate": RETRACTED} and english["text"].startswith("[zh-TW→en] ")


def test_held_back_words_return_if_the_louder_device_understood_nothing(virtual):
    assert speakerphone(virtual, ["Jin"], "")[0] == {"Samson": COMMITTED, "Kate": RETRACTED}


def test_louder_device_keeps_its_own_users_words(virtual):
    states, _, _ = speakerphone(virtual, ["It's"], "It's cold today", own_final="一次可投得")
    assert states == {"Samson": RETRACTED, "Kate": COMMITTED}


@pytest.mark.parametrize("by", [10, -6])
@pytest.mark.parametrize("text", ["How are you?", "How are you？", "Thank you."])
@pytest.mark.parametrize("first", ["zh", "en"])
def test_short_english_heard_by_the_chinese_phone_too(text, by, first):
    """Too short to compare the sound. It belongs to the English device, whichever is louder."""
    talk, sound = Crosstalk(), voice(1, 0.6)
    for id_, levels in (("en", sound), ("zh", fainter(sound, by))):
        talk.hear(id_, 10.6, levels), talk.start(id_, id_, 10), talk.end(id_, 10.6)
        talk.note(id_, text, other_language(text, {"zh": "zh-TW"}.get(id_, id_)), False)
    answers = {id_: talk.settle(id_, talk.talks[id_].wrong_language) for id_ in sorted(("zh", "en"), key=lambda x: x != first)}
    assert answers == {"zh": True, "en": False}


@pytest.mark.parametrize("seconds", [0.6, 3])
@pytest.mark.parametrize("by", [10, -6])
@pytest.mark.parametrize("text, speaker, other", [
    ("¿Cómo estás?", "es", "en"), ("How are you?", "en", "es"), ("Guten Morgen.", "de", "en"), ("Terima kasih.", "id", "vi")])
@pytest.mark.parametrize("speaker_first", [True, False])
def test_latin_letters_heard_by_two_phones_belong_to_the_one_in_that_language(text, speaker, other, by, seconds, speaker_first):
    talk, sound = Crosstalk(), voice(1, seconds)
    for id_, levels in ((other, sound), (speaker, fainter(sound, by))):
        talk.hear(id_, 10 + seconds, levels), talk.start(id_, id_, 10), talk.end(id_, 10 + seconds)
        talk.note(id_, text, other_language(text, id_), False)
    order = [speaker, other] if speaker_first else [other, speaker]
    answers = {id_: talk.settle(id_, talk.talks[id_].wrong_language) for id_ in order}
    assert answers == {speaker: False, other: True}


def test_short_sentences_with_the_same_text_are_one():
    sound = voice(1, 0.6)
    for texts, copies in ((("Ja, genau.", "Ja genau"), 1), (("Ja, genau.", "Nein danke"), 0)):
        talk = Crosstalk()
        for id_, levels, text in (("a", sound, texts[0]), ("b", fainter(sound, 5), texts[1])):
            talk.hear(id_, 10.6, levels), talk.start(id_, id_, 10), talk.end(id_, 10.6), talk.note(id_, text, False, False)
        assert [talk.settle("a"), talk.settle("b")] == [False, bool(copies)]


@pytest.mark.parametrize("seconds", [0.6, 3])
@pytest.mark.parametrize("partials", [[], ["How"], ["How are you", "おはよう"]])
def test_third_language_belongs_to_nobody(virtual, seconds, partials):
    """A Japanese and a Chinese phone both hear English."""
    from types import SimpleNamespace

    class Screens:
        def __init__(self): self.told = []
        def segment(self, segment, lang): ...
        def people(self): ...
        def notice(self, person_id, code): self.told.append(code)
        def status(self): ...

    async def run():
        room, screens = Room(), Screens()
        pipeline = Pipeline(room, SimpleNamespace(label="test", needs_audio=True), FakeTranslator(0.01), screens)
        a, b = room.join("A", "ja", 0), room.join("B", "zh-TW", 0)
        revs = {a.id: [0], b.id: [0]}
        for n in range(3):
            at, sound, heard = 10 * n + 10, voice(n, seconds), []
            for person, levels in ((a, sound), (b, fainter(sound, 8))):
                pipeline.crosstalk.hear(person.id, at + seconds, levels)
                pipeline._at[person.id] = at + 0.2
                heard.append(pipeline._start(person))
                pipeline.crosstalk.end(heard[-1].id, at + seconds)
            steps = [(heard[0], p, False) for p in partials if n == 0] + [(s, "How are you?", True) for s in heard]
            for segment, text, final in steps:
                pipeline._heard(segment, text, final)
                await asyncio.sleep(0.2)
                for person in (a, b):  # a phone ignores everything that isn't newer
                    if n == 0 and (view := room.view(heard[0], person)) and view["rev"] != revs[person.id][-1]:
                        revs[person.id].append(view["rev"])
            if n == 0:
                views = [[v for s in room.segments if (v := room.view(s, p)) and v["state"] == COMMITTED] for p in (a, b)]
                told = list(screens.told)
        await pipeline.close()
        return views, told, screens.told, revs

    views, told_early, told, revs = virtual(run())
    for lines, lang in zip(views, ("ja", "zh-TW"), strict=True):
        assert [(v["speaker"], v["source"], v["text"]) for v in lines] == [(None, "How are you?", f"[ja→{lang}] How are you?")]
    assert told_early == [] and told == ["wrong_language"]
    assert all(r == sorted(r) for r in revs.values())


def test_no_translation_line_for_readers_of_that_language():
    room = Room()
    a, b = room.join("A", "ja", 0), room.join("B", "en", 0)
    segment = room.start(a.id, 0)
    segment.foreign = True
    room.commit(segment, "How are you?", 1)
    assert room.targets(segment, 1) == {"ja", "en"}
    room.translate(segment, "en", 1, "How are you", final=True)
    view = room.view(segment, b)
    assert (view["source"], view["text"], view["speaker"]) == ("How are you?", "", None)


@pytest.mark.parametrize("nearer", ["short", "long"])
def test_copy_inside_a_sentence_that_noise_keeps_open(nearer):
    """The speakerphone started with noise, 5 s before, and is still listening."""
    talk, sound = Crosstalk(), voice(1, 1)
    near, far = sound, fainter(sound, 8)
    talk.hear("long", 18, mix([-58] * 400, [-90] * 250 + (near if nearer == "long" else far) + [-90] * 100))
    talk.hear("short", 16, [-70] * 10 + (near if nearer == "short" else far))
    talk.start("s1", "long", 10), talk.start("s2", "short", 15), talk.end("s2", 16)
    talk.note("s1", "Looks pretty good。", True, False), talk.note("s2", "Looks pretty good.", True, True)
    first = talk.settle("s2", True)
    talk.end("s1", 18), talk.note("s1", "Looks pretty good。", True, True)
    assert (first, talk.settle("s1", True)) == ((False, True) if nearer == "short" else (True, False))


@pytest.mark.parametrize("text", ["看起來不錯。", "看起来不错。", "你好嗎？", "謝謝", "謝謝。", "好的", "可以", "我知道", "不好意思", "一起去吃飯", "沒有", "今天天氣很冷"])
def test_short_chinese_on_a_japanese_phone(text):
    assert other_language(text, "ja") and not other_language(text, "zh-TW")


@pytest.mark.parametrize("text", ["大丈夫", "了解。", "会議中", "今日", "我慢", "東京都", "全部", "目的地", "国際会議", "何時？", "多分", "最高！", "看護師", "不可能", "有名"])
def test_short_japanese_without_kana(text):
    assert not other_language(text, "ja")


@pytest.mark.parametrize("text, lang", [
    ("Today Microsoft blocks seven thousand password attacks", "en"), ("¿Cómo estás?", "es"), ("Guten Morgen", "de"), ("Cảm ơn", "vi"),
    ("Terima kasih", "id"), ("今天天氣很冷", "zh-TW"), ("這個是透過 QuickTunnel 來進行通訊", "zh-TW"), ("ありがとう", "ja"),
    ("Google Meet でお願いします", "ja"), ("내일 만나요", "ko"), ("Let's meet in 台北 tomorrow at three", "en"), ("3:30", None)])
def test_language_of(text, lang):
    assert language_of(text) == lang


def one_phone_hears(virtual, heard, people, partials=()):
    """Only the first person's phone hears it. `people`: (name, language). Returns what each of them sees, and the notices."""
    from types import SimpleNamespace

    class Screens:
        def __init__(self): self.told, self.sent = [], []
        def segment(self, segment, lang): self.sent.append(lang)
        def people(self): ...
        def notice(self, person_id, code): self.told.append(code)
        def status(self): ...

    async def run():
        room, screens = Room(), Screens()
        pipeline = Pipeline(room, SimpleNamespace(label="test", needs_audio=True), FakeTranslator(0.01), screens)
        joined = [room.join(name, lang, 0) for name, lang in people]
        revs = {p.id: [-1] for p in joined}
        for n in range(4):
            segment = pipeline._start(joined[0])
            for text, final in [*((p, False) for p in partials), (heard, True)]:
                pipeline._heard(segment, text, final)
                for _ in range(20):
                    await asyncio.sleep(0.05)
                    for p in joined:
                        if n == 0 and (view := room.view(segment, p)) and view["rev"] != revs[p.id][-1]:
                            revs[p.id].append(view["rev"])
        views = [room.view(room.segments[0], p) for p in joined]
        await pipeline.close()
        assert all(r == sorted(r) for r in revs.values())  # a phone ignores everything that isn't newer
        return [(v["speaker"] and v["speaker"]["name"], v["text"]) for v in views], screens.told

    return virtual(run())


@pytest.mark.parametrize("partials", [(), ("今天很冷",), ("今天很冷", "It is very", "今天很冷")])
def test_words_belong_to_the_only_person_who_uses_that_language(virtual, partials):
    """Another phone was nearer, or the speaker's own one heard nothing."""
    people = [("Samson", "zh-TW"), ("Kate", "en"), ("Ken", "ja")]
    views, told = one_phone_hears(virtual, "It is very cold today", people, partials)
    assert views == [("Kate", "[en→zh-TW] It is very cold today"), ("Kate", "It is very cold today"), ("Kate", "[en→ja] It is very cold today")]
    assert told == []  # nothing is wrong with the setting of Samson's phone


@pytest.mark.parametrize("people", [[("Samson", "zh-TW"), ("Ken", "ja")], [("Samson", "zh-TW"), ("Kate", "en"), ("Bob", "en")]])
def test_words_belong_to_nobody_if_no_one_or_several_use_that_language(virtual, people):
    views, told = one_phone_hears(virtual, "It is very cold today", people)
    assert {speaker for speaker, _ in views} == {None} and told == ["wrong_language"]


def test_japanese_heard_by_a_chinese_phone_keeps_its_characters(virtual):
    views, _ = one_phone_hears(virtual, "明日の会議で会いましょう", [("Samson", "zh-TW"), ("Ken", "ja")])
    assert views[1] == ("Ken", "明日の会議で会いましょう")
