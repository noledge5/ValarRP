"""The author's own picture for the character (decision 401): what is let in, and what is not. Runs with VALAR_SETTING=academy."""

import json
import re

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn  # noqa: F401 (fixture)
from tests.academy.test_backdrop import app  # noqa: F401 (fixture)
from tests.test_web import Browser
from valar import own_picture

JPEG = {"CONTENT_TYPE": "image/jpeg", "HTTP_ACCEPT": "application/json"}


def part(kind, body):
    return bytes([0xFF, kind]) + (len(body) + 2).to_bytes(2, "big") + body


def jpeg(width=768, height=768, *, frame=0xC0, notes=(), scan=b"\x12\x34\xff\x00\x56"):
    size = b"\x08" + height.to_bytes(2, "big") + width.to_bytes(2, "big") + b"\x01\x01\x11\x00"
    return (b"\xff\xd8" + part(0xE0, b"JFIF\x00\x01\x01") + b"".join(part(*note) for note in notes) + part(0xDB, bytes(65))
            + part(frame, size) + part(0xC4, bytes(20)) + part(0xDA, b"\x01\x01\x00\x00\x3f\x00") + scan + b"\xff\xd9")


@pytest.fixture
def browser(app):  # noqa: F811
    return Browser(app)


def send(browser, data, headers=None, player=PLAYER):  # noqa: F811
    return browser.call("POST", f"/spiel/{player}/bild", raw=data, headers={**JPEG, **(headers or {})})


def stored(app):  # noqa: F811
    return own_picture.path(app.painter.folder, PLAYER)


def test_the_picture_is_shown_everywhere_and_can_be_taken_away(app, browser):  # noqa: F811
    assert f"/bild/{PLAYER}" not in browser.get(f"/spiel/{PLAYER}").text
    answer = send(browser, jpeg())
    assert answer.status.startswith("200") and json.loads(answer.text)["eigen"] is True
    page = browser.get(f"/spiel/{PLAYER}").text
    assert len(re.findall(rf'<img class="ich-bild" src="/bild/{PLAYER}\?v=\d+"', page)) == 2
    picture = browser.get(f"/bild/{PLAYER}")
    assert picture.headers["Content-Type"] == "image/jpeg" and picture.headers["Cache-Control"].startswith("private")
    gone = browser.post(f"/spiel/{PLAYER}/bild/weg", {}, headers={"HTTP_ACCEPT": "application/json"})
    assert json.loads(gone.text)["eigen"] is False and not stored(app).exists()
    assert f"/bild/{PLAYER}" not in browser.get(f"/spiel/{PLAYER}").text


def test_what_a_camera_writes_beside_the_picture_is_not_kept(app, browser):  # noqa: F811
    exif = b"Exif\x00\x00GPS 52.5200 13.4050 Phone"
    send(browser, jpeg(notes=[(0xE1, exif), (0xFE, b"a comment"), (0xED, b"Photoshop")]) + b"<script>behind the end</script>")
    kept = stored(app).read_bytes()
    assert kept == jpeg() and b"GPS" not in kept


@pytest.mark.parametrize("data", [
    b"", b"\x89PNG\r\n\x1a\n" + bytes(80), b"<svg xmlns='http://www.w3.org/2000/svg'><script>1</script></svg>", b"\xff\xd8\xff", jpeg()[:60], jpeg()[:-2],
    jpeg(20, 20), jpeg(1025, 700), jpeg(700, 60000), jpeg(frame=0xC3), b"\xff\xd8\xff\xe0\x00\x00" + bytes(40), b"\xff\xd8" + part(0xDA, b"\x00") + b"\xff\xd9"])
def test_what_is_no_square_jpeg_of_ours_is_refused(app, browser, data):  # noqa: F811
    assert send(browser, data).status[:3] in ("400", "413") and not stored(app).exists()


def test_a_refused_picture_leaves_the_old_one(app, browser):  # noqa: F811
    send(browser, jpeg())
    assert send(browser, b"\xff\xd8\xffnothing").status.startswith("400")
    assert stored(app).read_bytes() == jpeg() and [f.name for f in stored(app).parent.iterdir()] == [f"{PLAYER}.jpg"]


def test_too_large_a_body_is_not_even_read(app, browser):  # noqa: F811
    assert send(browser, jpeg(), {"CONTENT_LENGTH": str(own_picture.MAX_BYTES + 1)}).status.startswith("413")
    assert send(browser, jpeg(), {"CONTENT_LENGTH": "many"}).status.startswith("400")
    assert send(browser, jpeg(), {"CONTENT_LENGTH": "-5"}).status.startswith("413")
    assert not stored(app).exists()


def test_another_site_and_another_kind_are_refused(app, browser):  # noqa: F811
    assert send(browser, jpeg(), {"HTTP_ORIGIN": "https://elsewhere.example"}).status.startswith("403")
    assert send(browser, jpeg(), {"CONTENT_TYPE": "image/png"}).status.startswith("415")
    assert send(browser, jpeg(), {"CONTENT_TYPE": "multipart/form-data; boundary=x"}).status.startswith("415")
    assert browser.post(f"/spiel/{PLAYER}/bild/weg", {}, headers={"HTTP_ORIGIN": "https://elsewhere.example"}).status.startswith("403")
    assert browser.get(f"/spiel/{PLAYER}/bild").status[:3] in ("404", "405") and not stored(app).exists()


@pytest.mark.parametrize("player", ["nobody", "..", "%2e%2e", "../../etc", "a b"])
def test_only_for_a_character_there_is(app, browser, player):  # noqa: F811
    assert send(browser, jpeg(), player=player).status[:3] in ("403", "404", "413", "415")
    assert not list(app.painter.folder.rglob("*.jpg"))


def test_a_name_never_becomes_a_way_out_of_the_folder(tmp_path):
    for key in ("../x", "a/b", "", "x" * 61, "Ä", "a.b"):
        assert own_picture.path(tmp_path, key) is None
        with pytest.raises(own_picture.NoPicture):
            own_picture.keep(tmp_path, key, jpeg())
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("then, kept", [({}, False), ({"dann": "neu"}, True)])
def test_the_picture_goes_with_the_character_unless_the_sheet_starts_over(app, browser, then, kept):  # noqa: F811
    send(browser, jpeg())
    assert browser.post(f"/figur/{PLAYER}/loeschen", {"sicher": "1", **then}).status[:3] in ("302", "303")
    assert stored(app).exists() is kept
