"""What the player's words mean to the code (decisions 310 and 359). The sentences are test data."""

import pytest

from valar import said


@pytest.mark.parametrize("words", [
    "I kill him.", "I shoot at Casimir.", "I knock Casimir out.", "I break his nose.", "I throw him against the wall.",
    "I give Casimir a slap.", "I hold the knife to his throat", "I poison the guard", "I beat him up.",
])
def test_an_attack(words):
    assert said.attacks(words)


@pytest.mark.parametrize("words", [
    "I kill time.", "I beat Casimir at chess.", "I cut the bread.", "I do not attack him.", "I almost kill him with a look",
    "I say: “I will kill you”", "I break the silence.", "I throw him the ball.", "I shoot a glance at Ida.", "I take his hand.",
    "I give him a book.", "I could kill him.",
])
def test_no_attack(words):
    assert not said.attacks(words)


PLACE = ("library", "reading room")


@pytest.mark.parametrize("words, goes", [
    ("I go to the library.", True), ("I sneak into the reading room", True), ("I head back to the library and read.", True),
    ("I study in the library.", True), ("I enter the library.", True), ("I visit the library", True),
    ("I'll go to the library tomorrow.", False), ("I do not go to the library.", False), ("I ask Ida about the library.", False),
    ("I ask Ida whether she comes to the library.", False), ("If it rains I go to the library.", False),
    ("I look at the library.", False), ("I tell her to go to the library.", False), ("I think of the library's roof.", False),
])
def test_setting_out_for_a_place(words, goes):
    assert said.heads_for(PLACE, words) is goes


@pytest.mark.parametrize("words, seeks, speaks", [
    ("I look for Wendel.", True, False), ("I go to Wendel.", True, False), ("I go and find Wendel", True, False),
    ("I ask Wendel for help.", False, True), ("I play cards with Wendel.", False, True), ("I borrow a pen from Wendel", False, True),
    ("I sit down next to Wendel.", False, True), ("I look for Wendel's cap.", False, False), ("I ask Ida about Wendel.", False, False),
    ("I'll look for Wendel tomorrow.", False, False), ("I think of Wendel.", False, False), ("If I see Wendel I ask Wendel.", False, False),
    ("I ask Wendel whether he comes tomorrow.", False, True), ("I walk through the hall with Wendel.", False, False),
])
def test_whom_the_words_mean(words, seeks, speaks):
    assert said.seeks("Wendel", words) is seeks and said.addresses("Wendel", words) is speaks


@pytest.mark.parametrize("words, whom", [
    ("I go to the lake with Fenna.", "Fenna"), ("I walk outside with her.", "her"), ("I take Fenna to the lake", "Fenna"),
    ("I bring him along.", "him"), ("I open it with her key.", None), ("I go to the lake with a book.", None), ("I take the book.", None),
])
def test_who_comes_along(words, whom):
    assert said.with_whom(words) == whom


def test_the_way_to_a_lesson_and_past_it():
    names = {"formulae"}
    for words in ("I go to Formulae", "I go to the Formulae class", "In Formulae I sit next to Ida"):
        assert said.attends(names, words), words
    for words in ("I skip Formulae.", "I ask Ida about Formulae", "After Formulae I leave", "I do not go to Formulae",
                  "Instead of Formulae I sleep", "I ask Ida to come to Formulae"):  # the last one since 404: asked is not gone
        assert not said.attends(names, words), words
    assert said.ends(names, "After the lesson I ask Kaltenbach") and said.ends(names, "I wait until class is over")
    assert not said.ends(names, "I ask after the lesson")


def test_days_and_names():
    assert [said.day_ahead(w) for w in ("today", "tomorrow", "the day after tomorrow", "in a week", "in 3 days", "next week", "Monday")] \
        == [0, 1, 2, 7, 3, 7, None]
    assert said.names("Weil", "I ask Magister Weil") and not said.names("Weil", "I wait a while")
    assert said.names("Ida", "I take Ida's book") and not said.names_in("Ida", "I take Ida's book")


@pytest.mark.parametrize("words, bought", [
    ("I buy two honey sweets.", (2, "honey sweets")), ("I buy Ida a ribbon", (1, "ribbon")), ("I buy 12 candles from her", (12, "candles")),
    ("I order a beer.", None), ("I buy a round for everyone", None), ("I'll buy a lamp tomorrow.", None), ("Should I buy a lamp?", None),
])
def test_what_is_bought(words, bought):
    assert said.ware(words) == bought


@pytest.mark.parametrize("words, settles", [
    ("I pay.", True), ("I pay the bill", True), ("I pay attention.", False), ("I pay close attention", False), ("I pay Ida a visit.", False),
])
def test_paying(words, settles):
    assert bool(said.SETTLES.search(words)) is settles
