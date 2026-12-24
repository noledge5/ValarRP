"""What German words mean to the code (decision 310). The sentences are test data."""

import pytest

from valar import said

FORMULAS = ["Stoß", "Federheben", "Knacks", "Funke", "Schein", "Wärme", "Gleißen", "Schildhand", "Stille Luft", "Siegel",
            "Ruhe", "Beleben", "Flicken", "Das Gewebe fühlen", "Echo", "Finden"]


@pytest.mark.parametrize("words", [
    "Ich schlage ihm ins Gesicht.", "Ich haue Casimir von Dornhagen mit der Faust ins Gesicht.", "Ich schlage zu.",
    "Ich schlage Casimir", "Ich schlage Casimir nieder.", "Ich ohrfeige Ida.", "Ich trete ihn",
    "Ich trete Wendel gegen das Schienbein", "Ich verpasse ihm eine.", "ich schlage casimir ins gesicht",
    "Ich hole aus und schlage ihn noch einmal", "Ich will Casimir schlagen", "Ich würge ihn", "Ich schlage auf ihn ein",
    "Ich schlage zurück.", "Ich boxe ihn", "Ich gebe Casimir eine Ohrfeige", "Ich ramme ihm das Knie in den Magen",
])
def test_a_blow(words):
    assert said.blow(words)


@pytest.mark.parametrize("words", [
    "Ich schlage Ida Kessler vor, morgen zusammen zu lernen.", "Ich schlage ihr einen Handel vor.", "Ich schlage das Buch auf.",
    "Ich schlage im Lexikon nach", "Ich schlage die Decke zurück", "Ich schlage die Augen nieder.", "Ich trete ein.",
    "Ich trete zu Casimir.", "Ich trete ans Fenster.", "Ich trete ihm gegenüber.", "Ich haue ab.", "Ich schlage Alarm.",
    "Ich trete näher an Ida heran.", "Ich stoße mit Casimir an.", "Ich sage: „Ich schlage dich gleich“",
    "Ich will ihn im Schach schlagen", "Ich schlage vor, dass wir gehen", "Ich schlage mir gegen die Stirn",
])
def test_no_blow(words):
    assert not said.blow(words)


def test_a_touch_and_an_intimate_one():
    for words in ("Ich küsse Ida.", "Ich packe ihn am Arm.", "Ich greife ihr an den Hintern", "Ich ziehe sie an mich"):
        assert said.touch(words), words
    for words in ("Ich packe meine Sachen.", "Ich greife nach dem Buch.", "Ich fasse einen Entschluss.",
                  "Ich ziehe den Mantel an.", "Ich greife mir an die Brust"):
        assert not said.touch(words), words
    assert said.intimate("Ich packe Ida am Hintern") and said.intimate("Ich greife ihr in den Schritt")
    assert not said.intimate("Ich gehe einen Schritt vor")


@pytest.mark.parametrize("words", [
    "Ich wirke einen Zauber.", "Ich zaubere eine Flamme", "Ich wirke Funke auf die Kerze", "Ich benutze die Formel Ruhe",
    "Ich versuche es mit Stoß", "Ich versuche, Federheben auf das Tintenfass zu wirken", "Ich schöpfe rohe Magie",
    "Ich übe Schein", "Ich ziehe Kraft aus dem Sturm",
])
def test_magic(words):
    assert said.magic(words, FORMULAS)


@pytest.mark.parametrize("words", [
    "Ich lasse sie in Ruhe und schaue mich um.", "Ich genieße die Wärme des Feuers", "Ich breche das Siegel des Briefs",
    "Ich versuche, Ruhe zu bewahren", "Ich gebe ihm einen Stoß", "Ich höre ein Echo im Gang", "Ich frage sie nach dem Zauber",
    "Ich sage: „Kannst du zaubern?“", "Ich versuche, den Schlüssel zu finden", "Zum Schein stimme ich zu",
])
def test_an_everyday_word_casts_nothing(words):
    assert not said.magic(words, FORMULAS)


def test_the_way_to_a_lesson_and_past_it():
    names = said.lesson_words("Formelkunde")
    for words in ("Ich gehe zu Formelkunde", "Ich gehe in den Formelkunde-Unterricht", "Ich setze mich in Formelkunde neben Ida"):
        assert said.attends(names, words), words
    for words in ("Ich schwänze die Formelkunde.", "Ich frage Ida nach Formelkunde", "Nach der Formelkunde gehe ich",
                  "Ich lasse Formelkunde ausfallen", "Ich gehe nicht zur Formelkunde"):
        assert not said.attends(names, words), words
    assert said.attends(said.lesson_words("Geschichte der Reiche"), "Ich gehe zu Geschichte der Reiche")
    assert not said.attends(said.lesson_words("Geschichte der Reiche"), "Ich erzähle Ida eine Geschichte")
    assert not said.attends(said.lesson_words("Brauen"), "Ich will einen Trank brauen")
    assert said.ends(names, "Nach der Stunde frage ich Kaltenbach") and not said.ends(names, "Ich frage ihn nach der Stunde")


def test_days_names_and_learning():
    assert [said.day_ahead(w) for w in ("heute", "morgen", "übermorgen", "in einer Woche", "in 3 Tagen", "Montag")] \
        == [0, 1, 2, 7, 3, None]
    assert said.names("Weil", "Ich frage Magister Weil") and not said.names("Weil", "Ich gehe, weil es regnet")
    assert said.names("Ida", "Ich nehme Idas Buch") and not said.names("Kehr", "Ich will zurückkehren")
    assert said.learns("Ich lerne die Formel") and not said.learns("Ich lerne Casimir kennen")
    assert said.SLEEP.search("Ich gehe ins Bett") and said.MORNING.search("bis morgen") and not said.MORNING.search("Guten Morgen")


@pytest.mark.parametrize("words, nap", [
    ("Ich gehe schlafen.", True), ("Ich lege mich hin.", True), ("Ich mache ein Nickerchen.", True), ("Ich gehe jetzt ins Bett.", True),
    ("Ich will jetzt endlich schlafen.", True), ("Ich setze mich aufs Bett.", False), ("Ich kann nicht schlafen.", False),
    ("Ich gehe mit ihr ins Bett.", False), ("Ich schlafe mit ihr.", False), ("Ich sehe ihm beim Schlafen zu.", False),
    ("Ich lasse sie schlafen.", False),
])
def test_sleep_the_character_means_to_have_now(words, nap):
    assert bool(said.NAP.search(words)) is nap
