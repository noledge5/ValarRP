"""Faces for people without a name (decision 349)."""

import pytest

from valar import trades, webview


@pytest.mark.parametrize("name, key", [
    ("the baker", "baeckerin"), ("The old fisherman", "fischer"), ("gate guard", "wache"), ("the old woman", "alte"), ("an old man", "alter"),
    ("the ferryman", "faehrmann"), ("the ferryman", "faehrmann"), ("a young maid", None), ("the second guard", None),
    ("the landlady", None), ("Old one", None), ("Lene Achterberg", None), ("a student", None), ("", None), ("the farmer's dog", None),
])
def test_which_trade_a_name_means(name, key):
    assert trades.trade(name) == key


def test_every_trade_has_its_picture():
    assert all(webview.portrait(f"amt-{key}") for key in trades.TRADES)


def test_the_baker_has_a_face_and_a_stranger_an_empty_frame():
    shown = webview.render_narration("[[the baker]]“Five Pfennig, warm from the oven.”", [])
    assert "/bild/amt-baeckerin" in shown and "the baker" in shown
    assert "bild leer" in webview.render_narration("[[a lad]]“What do you want here?”", [])
