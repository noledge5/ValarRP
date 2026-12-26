"""Speech, the helpers' language and the names on the map as the player gets them (decisions 327, 339)."""

from types import SimpleNamespace

from valar import days, speech, webview
from valar.setting import in_language


def test_words_after_says_are_speech():
    assert speech.tidy("He says: [[Casimir]]You are looking for me? Then ask.") == "He says: [[Casimir]]“You are looking for me? Then ask.”"
    assert speech.tidy("He says: [[Casimir]]“Yes.” He leaves.") == "He says: [[Casimir]]“Yes.” He leaves."


def test_the_helpers_are_told_the_language_and_the_name():
    system, user = days.messages([], 3, [], "Xara Vell")
    assert system["content"].endswith("Write every text in English; names stay as they are.") and "Xara Vell" in user["content"]
    assert in_language("x").startswith("x\n")


def test_two_marked_quotes_without_a_space_are_both_speech():  # found playing: the second one stood as prose (339)
    cast = [SimpleNamespace(npc_id="lorch", name="Fenna Lorch", pronouns="she")]
    text = "[[Fenna Lorch]]“They are cursed.”[[Fenna Lorch]]“But do not ask me.” With these words she leaves."
    assert [(kind, part) for kind, part, _ in webview.dialogue_parts(text, cast)][0] == (
        "speech", "“They are cursed.” “But do not ask me.”")


def test_the_names_on_the_map_stay_on_the_page_and_apart():  # decision 339
    spots = {"wood": (50.0, 100.0), "gate": (500.0, 300.0), "shoals": (560.0, 330.0), "landing": (500.0, 380.0), "edge": (980.0, 500.0)}
    labels = {"wood": "Blackpine Wood", "gate": "Gate Court", "shoals": "Crystal Shoals", "landing": "Ferry Landing", "edge": "watch house"}
    at = webview.map_labels(spots, labels, 10, 1000, 800)
    boxes = [(x - len(labels[k]) * 10, y - 34, x + len(labels[k]) * 10, y + 10) for k, (x, y) in at.items()]
    assert all(b[0] >= 0 and b[2] <= 1000 for b in boxes)
    assert not any(a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3] for i, a in enumerate(boxes) for b in boxes[:i])
