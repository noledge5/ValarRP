"""Portraits beside spoken lines (decision 271)."""

from types import SimpleNamespace

import pytest

from tests.test_web import PLAYER, Browser, data_dir, game_db, make_app, test_wiki  # noqa: F401 (fixtures)
from valar import speech, webview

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
    assert html.startswith("<p>Lene grins.</p>")  # the prose stays apart from the spoken part (decision 273)
    assert '<div class="rede">' in html and 'src="/bild/achterberg?v=' in html and 'alt="Lene Achterberg"' in html
    assert '<b class="wer">Lene Achterberg</b>' in html
    empty = webview.render_paragraph("Casimir sneers. 'Peasant.'", CAST)  # not painted yet: an empty frame
    assert "<img" not in empty and 'class="bild leer"' in empty
    assert webview.render_paragraph("Lene walks off.", CAST) == "<p>Lene walks off.</p>"


def part(kind, text, npc_id=None):
    return (kind, text, next(((c.npc_id, c.name) for c in CAST if c.npc_id == npc_id), None))


def test_two_people_in_one_paragraph_each_get_their_own_part():  # decision 273
    parts = webview.dialogue_parts('Lene grins. "Eight sharp." Casimir sneers. "Peasant." The bell rings.', CAST)
    assert parts == [
        part("prose", "Lene grins."), part("speech", '"Eight sharp."', "achterberg"),
        part("prose", "Casimir sneers."), part("speech", '"Peasant."', "dornhagen"), part("prose", "The bell rings."),
    ]


def test_the_tag_stays_with_its_quote_and_the_same_speaker_goes_on():
    assert webview.dialogue_parts("“Wait,” Lene says. “I'm coming.” She grabs her bag.", CAST) == [
        part("speech", "“Wait,” Lene says. “I'm coming.”", "achterberg"), part("prose", "She grabs her bag."),
    ]
    assert webview.dialogue_parts("Lene leans in and whispers, “Casimir is lying.”", CAST) == [
        part("prose", "Lene leans in and whispers,"),  # the lead-in stays prose (decision 306)
        part("speech", "“Casimir is lying.”", "achterberg"),  # a name said is not the speaker
    ]


def test_the_box_holds_the_words_and_the_storytellers_mark_names_the_speaker():  # decision 306
    text = ("Lene looks at the door. [[Casimir von Dornhagen]]“Out,” he says, and then, after a long look across the"
            " whole of the crowded hall at nobody in particular, [[Casimir von Dornhagen]]“now.”")
    assert webview.dialogue_parts(text, CAST) == [  # unmarked, the nearest name (Lene) would have been guessed
        part("prose", "Lene looks at the door."),
        part("speech", "“Out,”", "dornhagen"),
        part("prose", "he says, and then, after a long look across the whole of the crowded hall at nobody in particular,"),
        part("speech", "“now.”", "dornhagen"),  # longer prose between two quotes leaves the box
    ]
    assert webview.dialogue_parts("[[the caretaker]]“Boots.”", CAST) == [("speech", "“Boots.”", ("", "the caretaker"))]
    assert speech.unmarked("[[Lene]]“Hi.” [[Lene]] waves.") == "“Hi.” Lene waves."
    html = webview.render_paragraph("“Wait,” Lene says. “I'm coming.”", CAST)
    assert '<span class="tag">Lene says.</span>' in html


def test_a_quote_right_after_a_quote_answers_it():
    text = "Kaltenbach taps the board. “Page nine.” Lene raises her hand. “Which book, Magister?” “The red one.”"
    assert [who for _, _, who in webview.dialogue_parts(text, CAST)][-2:] == [
        ("achterberg", "Lene Achterberg"), ("kaltenbach", "Magister Ruprecht Kaltenbach"),
    ]
    assert webview.dialogue_parts("Lene walks over. “Ready?” “Always.”", CAST)[-1] == part("speech", "“Always.”")


def test_the_server_sends_a_picture_by_id_only(game_db, data_dir, test_wiki, pictures):
    browser = Browser(make_app(data_dir, test_wiki))
    page = browser.get("/bild/kaltenbach")
    assert page.code == 200 and page.headers["Content-Type"] == "image/webp"
    assert browser.get("/bild/dornhagen").code == 404
    assert browser.get("/bild/../web.py").code == 404
    (pictures / "oswin-kappel.webp").write_bytes(b"RIFF....WEBP")  # ids with a hyphen too (decision 303)
    assert browser.get("/bild/oswin-kappel").code == 200
    photo = data_dir / "bilder" / "leute" / "kaltenbach.webp"  # decision 345: the shipped photograph of the cast wins
    photo.parent.mkdir(parents=True, exist_ok=True)
    photo.write_bytes(b"RIFF..PHOTO")
    assert browser.get("/bild/kaltenbach").text == "RIFF....WEBP"
    (photo.parent / "dornhagen.webp").write_bytes(b"RIFF..PHOTO")  # nobody shipped one: ComfyUI's
    assert browser.get("/bild/dornhagen").text == "RIFF..PHOTO"


def test_a_film_is_sent_in_the_part_that_is_asked_for(data_dir, test_wiki):  # decision 345: Safari insists on it
    browser = Browser(make_app(data_dir, test_wiki))
    whole = browser.get("/film/ferry_landing.mp4")
    size = int(whole.headers["Content-Length"])
    assert whole.code == 200 and whole.headers["Content-Type"] == "video/mp4" and whole.headers["Accept-Ranges"] == "bytes"

    def part(wanted):
        page = browser.get("/film/ferry_landing.mp4", headers={"HTTP_RANGE": wanted})
        return page.code, page.headers.get("Content-Range"), int(page.headers["Content-Length"])
    assert part("bytes=0-1") == (206, f"bytes 0-1/{size}", 2)
    assert part(f"bytes={size - 5}-") == (206, f"bytes {size - 5}-{size - 1}/{size}", 5)
    assert part("bytes=-5") == (206, f"bytes {size - 5}-{size - 1}/{size}", 5)
    assert part(f"bytes=5-{size * 2}") == (206, f"bytes 5-{size - 1}/{size}", size - 5)
    assert part(f"bytes={size}-") == (416, f"bytes */{size}", 0)
    assert part("bytes=9-3")[0] == 416 and part("items=1-2")[0] == 200
    assert browser.get("/film/../web.py").code == 404 and browser.get("/karten/burg.webp").code == 200
