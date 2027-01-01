import pytest

from ai_live_interpreter.room import COMMITTED, MAX_PEOPLE, OPEN, RETRACTED, Room, RoomFull


def room_of(*langs):
    room = Room()
    return room, *(room.join("", lang, 0) for lang in langs)


def test_resume_keeps_name_language_and_mute():
    room, a = room_of("ja")
    b = room.join("  Mei\n\u202e x ", "zh-TW", 0)
    assert b.name == "Mei x" and b.number == 2 and b.muted
    b.muted = False
    room.set_lang(b.id, "en")
    room.away(b.id, 5)
    assert room.open_mics() == 0
    assert room.resume("wrong") is None and room.resume("ü") is None
    assert room.resume(b.resume_token) is b and (b.name, b.lang, b.muted, b.away_since) == ("Mei x", "en", False, None)


def test_full_room_lets_go_of_people_long_away():
    room, *people = room_of(*["en"] * MAX_PEOPLE)
    room.away(people[3].id, 10)
    with pytest.raises(RoomFull):
        room.join("", "en", 100)
    room.join("", "en", 131)
    assert people[3].id not in room.people and len(room.people) == MAX_PEOPLE


def test_views_and_old_translations():
    room, a, b, c = room_of("zh-TW", "ja", "en")
    s = room.start(a.id, 0)
    assert room.view(s, a) is None and room.revise(s, "我們") and not room.revise(s, "我們")
    assert room.targets(s, 0) == {"ja", "en"}
    assert room.view(s, a)["text"] == "我們" and room.view(s, b) is None
    assert room.revise(s, "我們明天")
    assert room.translate(s, "ja", 2, "新")
    assert not room.translate(s, "ja", 1, "古い")
    assert room.view(s, b)["text"] == "新" and room.view(s, b)["state"] == OPEN
    assert room.commit(s, "我們明天見", 3) and not room.revise(s, "x") and not room.commit(s, "x", 3)
    assert room.translate(s, "ja", 3, "また明日", final=True) and not room.translate(s, "ja", 3, "late")
    assert room.view(s, b) | {"event": 0} == {"id": "s1", "event": 0, "speaker": {"id": "p1", "number": 1, "name": ""}, "lang": "zh-TW",
                                              "rev": 2, "text": "また明日", "state": COMMITTED}
    assert room.translate(s, "en", 3, "", final=True, failed=True)
    assert room.view(s, c)["untranslated"] and room.view(s, c)["text"] == "我們明天見"


def test_switching_language_keeps_old_lines():
    room, a, b = room_of("en", "ja")
    first = room.start(a.id, 0)
    room.revise(first, "one")
    room.set_lang(b.id, "ko")
    room.set_lang(b.id, "de")
    second = room.start(a.id, 1)
    assert (b.reads(first), b.reads(second)) == ("ja", "de")
    assert room.targets(first, 1) == {"ja"} and room.targets(second, 1) == {"de"}
    room.set_lang(a.id, "de")
    assert first.lang == "en" and a.reads(second) == "en"


def test_missed_lines_and_retraction():
    room, a, b = room_of("en", "en")
    one, two = room.start(a.id, 0), room.start(b.id, 0)
    room.revise(one, "one"), room.revise(two, "two")
    seen = room.event
    room.commit(one, "", 1)
    assert one.state == RETRACTED
    assert [(v["id"], v["state"]) for v in room.missed(a, seen)] == [("s1", RETRACTED)]
    assert [v["id"] for v in room.missed(a, 0)] == ["s2"]
    room.commit(two, "two.", 1)
    assert not room.retract(two, 5) and room.retract(two, 3.5)


def test_targets_skip_people_long_away_and_context_is_short():
    room, a, b = room_of("en", "ja")
    for i in range(60):
        room.commit(room.start(a.id, i), str(i), i)
    last = room.start(a.id, 70)
    assert [s.text for s in room.context(last)] == [str(i) for i in range(54, 60)] and len(room.segments) == 50
    room.away(b.id, 100)
    assert room.targets(last, 200) == {"ja"} and room.targets(last, 300) == set()
