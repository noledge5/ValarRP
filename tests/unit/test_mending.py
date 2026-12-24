"""A reply with a small fault keeps its story (decision 319)."""

import json

import pytest
from pydantic import ValidationError

from valar import changes, llm

TEXT = "Der Kies knirscht unter den Stufen, und der See liegt still im Nebel."
ADAPTER = changes.reply_adapter(templates=("student",), skills=("Stealth", "Athletics"), roll=True)
MOVE = {"type": "move", "to": "Tierhof", "new_place": None, "near": None}


def read(reply, last=False):
    return llm._read(ADAPTER, reply if isinstance(reply, str) else json.dumps(reply), last=last)


def test_a_description_that_is_too_long_is_cut_at_once():
    value = read({"text": TEXT, "changes": [MOVE | {"new_place": "Ein Hof voller Heu. " * 20}], "roll": None})
    assert value.text == TEXT and 100 < len(value.changes[0].new_place) <= 200
    assert value.changes[0].new_place.endswith("Heu.")


def test_words_behind_the_object_do_no_harm():
    assert read(json.dumps({"text": TEXT, "changes": [MOVE], "roll": None}) + "}\n```\nHere you go").changes[0].to == "Tierhof"


def test_the_story_behind_an_empty_text_is_found():
    story = TEXT * 2
    assert read({"changes": [MOVE], "roll": None, "text": [[None]], story: None}).text == story
    assert read({"changes": [], story: "Ida nickt."}).text == story + "\nIda nickt."


def test_every_piece_of_a_story_behind_an_empty_text_counts():
    reply = {"changes": [], "roll": None, "text": [[True]], "Ida Kessler": [[True]], TEXT * 2: "„Ja“, sagt sie.", "Sie geht.": [[17]]}
    assert read(reply).text == TEXT * 2 + "\n„Ja“, sagt sie.\nSie geht."
    long = read({"changes": [], "text": [[True]], (TEXT + " ") * 40: None}).text
    assert 1800 < len(long) <= changes.MAX_TEXT and long.endswith(".")


def test_a_broken_end_is_asked_again_once_and_then_forgiven():
    broken = json.dumps({"changes": [MOVE], "text": TEXT})[:-1] + ', "roll": {"skill": "Ste'
    with pytest.raises(ValidationError):
        read(broken)
    value = read(broken, last=True)
    assert value.text == TEXT and value.changes[0].to == "Tierhof" and value.roll is None


def test_a_whole_story_before_a_broken_end_counts_at_once():
    head = '{"changes": [' + json.dumps(MOVE) + '], "roll": null, "text": '
    assert read(head + '[[true]] , ' + json.dumps(TEXT * 2) + " \t\t\t").text == TEXT * 2
    assert read(head + json.dumps(TEXT) + "  \n \n").text == TEXT


def test_one_broken_change_is_asked_again_once_and_then_left_out():
    reply = {"text": TEXT, "changes": [{"type": "pay", "amount": "many"}, MOVE], "roll": None}
    with pytest.raises(ValidationError):
        read(reply)
    assert [c.type for c in read(reply, last=True).changes] == ["move"]


@pytest.mark.parametrize("reply", ["", "Unsinn", "[]", "{", "null", '{"changes": []}', '{"text": "x"}', '{"text": ' + "[" * 200_000])
def test_without_a_story_there_is_nothing_to_save(reply):
    for last in (False, True):
        with pytest.raises(ValidationError):
            read(reply, last=last)


def test_a_reply_that_writes_only_blanks_is_cut_off():
    import json as j
    read_lines = []

    def lines():
        for piece in ['{"text": "', TEXT, '"', *["\n  "] * 5000]:
            read_lines.append(piece)
            yield b"data: " + j.dumps({"choices": [{"delta": {"content": piece}}]}).encode()
    text, _ = llm.read_stream(lines(), lambda told: None)
    assert TEXT in text and len(read_lines) < 200
