"""The vault (decision 291): the world as notes, fed by play, edited between sessions.

Runs with VALAR_SETTING=academy."""

import io
import re
from wsgiref.util import setup_testing_defaults

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, turn  # noqa: F401 (fixture)
from tests.academy.test_threads import at, setup
from valar import context, vault
from valar.content import CONTENT
from valar.models import IntroduceNpc, KeepLore, OpenPlace, RememberNpc
from valar.setting import SETTING


@pytest.fixture
def box(tmp_path, monkeypatch):
    monkeypatch.setattr(vault, "LOOK_EVERY", 0)  # every look sees the notes
    return vault.Vault(tmp_path, CONTENT, SETTING.wiki_dir, SETTING.world)


def read(box, rel):
    return (box.root / rel).read_text(encoding="utf-8")


def write(box, rel, text):
    path = box.root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def game(conn):
    return vault.file_name(conn.execute("SELECT name FROM player").fetchone()[0])


def test_the_written_world_is_seeded_with_its_secrets_apart(box):
    asmus = read(box, "World/People/Konrad Asmus.md")
    assert "id: asmus" in asmus and "[[Ironwind Common Room]]" in asmus
    member = next(m for m in CONTENT.cast if m.secret)
    assert member.secret not in read(box, f"World/People/{member.name}.md")
    secret = read(box, f"Secrets/People/{member.name}.md")
    assert member.secret in secret and "spoiler: true" in secret
    thread = read(box, "Secrets/Threads/stall.md")
    assert "## Truth" in thread and "[[" not in thread  # a secret links to nothing
    assert (box.root / "World/Wiki/index.md").exists() and (box.root / "README.md").exists()
    assert box.world()[0] == CONTENT or box.world()[0].model_dump() == CONTENT.model_dump()


def test_an_edited_place_and_person_change_the_world(box, conn):
    path = box.root / "World/Places/Library.md"
    path.write_text(path.read_text(encoding="utf-8").replace(CONTENT.locations["library"].description,
                                                             "A drafty hall of books where the lamps never go out."),
                    encoding="utf-8")
    old = box.root / "World/People/Konrad Asmus.md"
    text = old.read_text(encoding="utf-8").replace(next(m for m in CONTENT.cast if m.npc_id == "asmus").description,
                                                   "A broad young man who laughs too loudly.")
    old.unlink()
    write(box, "World/People/Konrad Asmus-Brand.md", text)
    content = box.world()[0]
    assert content.locations["library"].description == "A drafty hall of books where the lamps never go out."
    asmus = next(m for m in content.cast if m.npc_id == "asmus")
    assert (asmus.name, asmus.description) == ("Konrad Asmus-Brand", "A broad young man who laughs too loudly.")
    box.sync(conn, CAMPAIGN, content)
    row = conn.execute("SELECT name, description FROM npc WHERE npc_id = 'asmus'").fetchone()
    assert tuple(row) == ("Konrad Asmus-Brand", "A broad young man who laughs too loudly.")
    setup(conn, "library", at(3, 11))
    text = context.build_context(conn, campaign_id=CAMPAIGN, player_id=PLAYER, content=content).render()
    assert "lamps never go out" in text


def test_an_edit_that_does_not_hold_is_listed_and_the_written_world_counts(box):
    path = box.root / "Secrets/Threads/stall.md"
    path.write_text(path.read_text(encoding="utf-8").replace("places:\n", "places:\n- Nowhere Land\n", 1),
                    encoding="utf-8")
    content = box.world()[0]
    assert content.threads["stall"] == CONTENT.threads["stall"]
    assert "Nowhere Land" in read(box, "_Problems.md") and "Nowhere Land" in read(box, "Secrets/Threads/stall.md")


def test_an_untouched_note_follows_the_repo_an_edited_one_stays(tmp_path, box):
    edited = box.root / "World/Places/Infirmary.md"
    edited.write_text(edited.read_text(encoding="utf-8") + "\nMy own line.\n", encoding="utf-8")
    changed = {key: place.model_copy(update={"description": place.description + " New in the repo."})
               if key in ("library", "infirmary") else place for key, place in CONTENT.locations.items()}
    vault.Vault(tmp_path, CONTENT.model_copy(update={"locations": changed}), SETTING.wiki_dir, SETTING.world)
    assert "New in the repo." in read(box, "World/Places/Library.md")
    assert "My own line." in read(box, "World/Places/Infirmary.md") and "New in the repo." not in read(box, "World/Places/Infirmary.md")


def test_play_feeds_the_game_folder(box, conn):
    setup(conn, "ironwind_room", at(3, 20))
    turn(conn, "g1", OpenPlace(name="Ironwind Latrine", description="A cold washroom off the tower passage."))
    turn(conn, "k1", KeepLore(about="Ironwind Common Room", text="The hearth is never let go out."))
    turn(conn, "p1", IntroduceNpc(template_id="student", name="Rosa Eck", description="A young woman with a split lip."))
    npc_id = conn.execute("SELECT npc_id FROM npc WHERE name = 'Rosa Eck'").fetchone()[0]
    turn(conn, "h1", RememberNpc(npc_id=npc_id, text="Shared bread at the feast.", step=1))
    conn.execute("UPDATE npc SET secret = 'She owes the hunters money.' WHERE npc_id = ?", (npc_id,))
    box.sync(conn, CAMPAIGN, CONTENT)
    folder = f"Games/{game(conn)}"
    place = read(box, f"{folder}/Places/Ironwind Latrine.md")
    assert "near: '[[Ironwind Common Room]]'" in place and "cold washroom" in place
    assert re.search(r"- \*\*Ironwind Common Room\*\*: The hearth is never let go out\. %%\d+%%", read(box, f"{folder}/Lore.md"))
    person = read(box, f"{folder}/People/Rosa Eck.md")
    assert "split lip" in person and "Shared bread at the feast." in person and "hunters" not in person
    assert "hunters" in read(box, f"Secrets/Games/{game(conn)}/People/Rosa Eck.md")
    assert "Rosa Eck" in read(box, f"{folder}/Bonds.md")


def test_the_authors_edits_come_back_into_the_game(box, conn):
    setup(conn, "ironwind_room", at(3, 20))
    turn(conn, "g1", OpenPlace(name="Ironwind Latrine", description="A cold washroom."))
    turn(conn, "k1", KeepLore(about="Ironwind Common Room", text="The hearth is never let go out."))
    turn(conn, "k2", KeepLore(about="Konrad Asmus", text="He hums marching songs."))
    turn(conn, "p1", IntroduceNpc(template_id="student", name="Rosa Eck", description="A young woman."))
    box.sync(conn, CAMPAIGN, CONTENT)
    folder = f"Games/{game(conn)}"
    lore = read(box, f"{folder}/Lore.md").splitlines()
    lore = [line.replace("never let go out", "let go out only on midsummer night") if "hearth" in line else line
            for line in lore if "marching" not in line] + ["- **Storm Hall**: The high table has one short leg."]
    write(box, f"{folder}/Lore.md", "\n".join(lore) + "\n")
    person = read(box, f"{folder}/People/Rosa Eck.md").replace("A young woman.", "A fencer from the coast.")
    write(box, f"{folder}/People/Rosa Eck.md", person)
    write(box, f"{folder}/Places/Ironwind Latrine.md",
          read(box, f"{folder}/Places/Ironwind Latrine.md").replace("A cold washroom.", "A washroom that smells of lime."))
    write(box, f"{folder}/People/Old Hennig.md", "---\ntemplate: castle-staff\nhome: '[[Storm Hall]]'\n---\nThe cook's deaf uncle.\n")
    write(box, f"{folder}/Places/Hearth nook.md", "---\nnear: '[[Ironwind Common Room]]'\n---\nA bench by the fire.\n")
    write(box, f"{folder}/Places/Nowhere.md", "---\ntype: place\n---\nNo near given.\n")
    box.sync(conn, CAMPAIGN, CONTENT)
    assert sorted(tuple(r) for r in conn.execute("SELECT about, text FROM lore")) == [
        ("Ironwind Common Room", "The hearth is let go out only on midsummer night."),
        ("Storm Hall", "The high table has one short leg.")]
    assert conn.execute("SELECT description FROM npc WHERE name = 'Rosa Eck'").fetchone()[0] == "A fencer from the coast."
    assert conn.execute("SELECT description FROM grown_place WHERE name = 'Ironwind Latrine'").fetchone()[0] == (
        "A washroom that smells of lime.")
    hennig = conn.execute("SELECT location_id, home, role FROM npc WHERE name = 'Old Hennig'").fetchone()
    assert tuple(hennig) == ("storm_hall", "storm_hall", "staff")
    assert conn.execute("SELECT parent_id FROM grown_place WHERE name = 'Hearth nook'").fetchone()[0] == "ironwind_room"
    assert "id: " in read(box, f"{folder}/People/Old Hennig.md")  # written again under its id
    assert "Nowhere" in read(box, "_Problems.md") and (box.root / folder / "Places/Nowhere.md").exists()
    assert "midsummer" in read(box, f"{folder}/Lore.md") and "Storm Hall" in read(box, f"{folder}/Lore.md")


def test_the_vault_is_served_over_webdav(tmp_path):
    from valar import web

    app = web.App(tmp_path, with_vault=True)

    class Connection(io.BytesIO):
        """Like the plain server's socket: past the body it waits for more instead of ending."""

        def read(self, size=-1):
            if self.tell() >= len(self.getvalue()):
                raise AssertionError("read past the body: a real connection would hang here")
            return super().read(size)

    def call(method, path, body=b""):
        environ = {"REQUEST_METHOD": method, "PATH_INFO": path, "wsgi.input": Connection(body),
                   "CONTENT_LENGTH": str(len(body)), "HTTP_HOST": "localhost"}
        setup_testing_defaults(environ)
        environ["HTTP_HOST"] = "localhost"
        status = []
        out = b"".join(app(environ, lambda s, h, *a: status.append(s)))
        return status[0], out

    status, out = call("GET", "/vault/README.md")
    assert status.startswith("200") and b"Remotely Save" in out
    assert call("PROPFIND", "/vault/World/", b"")[0].startswith("207")
    assert call("PUT", "/vault/World/notes.md", b"hello")[0].startswith(("201", "204"))
    assert (tmp_path / "vault/World/notes.md").read_bytes() == b"hello"
