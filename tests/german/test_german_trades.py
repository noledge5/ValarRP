"""Faces for people without a name (decision 349)."""

import pytest

from valar import trades, webview


@pytest.mark.parametrize("name, key", [
    ("die Bäckerin", "baeckerin"), ("Der alte Fischer", "fischer"), ("Torwache", "wache"), ("die Alte", "alte"), ("ein Alter", "alter"),
    ("der Fährmann", "faehrmann"), ("the ferryman", "faehrmann"), ("eine junge Magd", None), ("die zweite Wache", None),
    ("die Wirtin", None), ("Alter", None), ("Lene Achterberg", None), ("ein Schüler", None), ("", None), ("Bauers Hund", None),
])
def test_which_trade_a_name_means(name, key):
    assert trades.trade(name) == key


def test_every_trade_has_its_picture():
    assert all(webview.portrait(f"amt-{key}") for key in trades.TRADES)


def test_the_baker_has_a_face_and_a_stranger_an_empty_frame():
    shown = webview.render_narration("[[die Bäckerin]]„Fünf Pfennig, warm aus dem Ofen.“", [])
    assert "/bild/amt-baeckerin" in shown and "die Bäckerin" in shown
    assert "bild leer" in webview.render_narration("[[ein Bursche]]„Was willst du hier?“", [])
