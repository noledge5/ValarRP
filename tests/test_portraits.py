"""Portraits beside spoken lines (decision 271)."""

from types import SimpleNamespace

import pytest

from tests.test_web import PLAYER, Browser, data_dir, game_db, make_app, test_wiki  # noqa: F401 (fixtures)
from valar import webview

CAST = [
    SimpleNamespace(npc_id="kaltenbach", name="Magister Ruprecht Kaltenbach"),
    SimpleNamespace(npc_id="achterberg", name="Lene Achterberg"),
    SimpleNamespace(npc_id="dornhagen", name="Casimir von Dornhagen"),
]


@pytest.fixture
def pictures(tmp_path, monkeypatch):
    monkeypatch.setattr(webview, "PORTRAIT_DIR", tmp_path)
    for npc_id in ("kaltenbach", "achterberg"):
        (tmp_path / f"{npc_id}.webp").write_bytes(b"RIFF....WEBP")
    return tmp_path


def test_the_speaker_is_the_person_named_nearest_the_quote():
    assert webview.speaker("Kaltenbach folds his arms. 'Who volunteers?'", CAST)[0] == "kaltenbach"
    assert webview.speaker("You catch Lene in the corridor. She frowns. \"Tonight?\"", CAST)[0] == "achterberg"
    assert webview.speaker("“Fine,” says Casimir, while Kaltenbach looks away.", CAST)[0] == "dornhagen"
    assert webview.speaker("Kaltenbach's coat creaks. Nobody speaks.", CAST) is None
    assert webview.speaker("'Who is there?' a voice asks.", CAST) is None


def test_a_spoken_line_gets_the_picture_when_there_is_one(pictures):
    html = webview.render_paragraph("Lene grins. 'Eight sharp.'", CAST)
    assert 'class="spricht"' in html and 'src="/bild/achterberg"' in html and 'alt="Lene Achterberg"' in html
    empty = webview.render_paragraph("Casimir sneers. 'Peasant.'", CAST)  # not painted yet: an empty frame
    assert "<img" not in empty and 'class="bild leer"' in empty
    assert "<img" not in webview.render_paragraph("Lene walks off.", CAST)


def test_the_server_sends_a_picture_by_id_only(game_db, data_dir, test_wiki, pictures):
    browser = Browser(make_app(data_dir, test_wiki))
    page = browser.get("/bild/kaltenbach")
    assert page.code == 200 and page.headers["Content-Type"] == "image/webp"
    assert browser.get("/bild/dornhagen").code == 404
    assert browser.get("/bild/../web.py").code == 404
