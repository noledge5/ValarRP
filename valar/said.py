"""What the player's own words mean, in German (decision 310).

The code reads the player's input in many places: whether they lay hands on someone, use magic, go to bed, wait, go to a
lesson, learn a formula, name a person. Those patterns were English only; in a German game none of them fired, so the
rules of decisions 256, 258, 289 and 299 were silently off, and formulas whose German names are everyday words ("Ruhe",
"Schein", "Finden") forced a roll on magic where nobody cast anything ("Ich lasse sie in Ruhe").

Everything here answers for German text. The callers ask it beside their English patterns when `GERMAN` is true.
German puts half of its verb at the end of the clause ("schlage ihr etwas vor"), so most answers look at one clause."""

import functools
import re

from valar.setting import PLACE_NAMES, SETTING, german_words

GERMAN = SETTING.rules.language == "German"

SPEECH = re.compile(r"[\"“”„«»][^\"“”„«»]*[\"“”„«»]")
_END = re.compile(r"[.,;:!?\n]|\s(?:und|aber|oder|während|bevor|damit)\s"
                  # "und gehe dann in die Halle" is one clause (measured: they stayed where they were, 343)
                  r"|\sdann\s(?=\w+\s+ich\b)", re.IGNORECASE)
_PRONOUN = r"(?:ihn|ihm|ihr|sie|ihnen|euch|dich|dir)"
# a name straight after the verb: capitalised, and not one of the nouns these verbs commonly take
_NAME = (r"(?-i:(?!(?:Alarm|Krach|Lärm|Wurzeln?|Zeit|Holz|Funken|Wellen|Rad|Notizen|Seiten?|Sachen|Mut|Luft|Platz|Wasser"
         r"|Tee|Brot|Bücher|Koffer|Taschen?|Kleider|Vertrauen|Abstand|Wache|Ausschau|Schritt)\b)[A-ZÄÖÜ][\wäöüß-]+)")
_ADVERB = (r"(?:(?:jetzt|sofort|einfach|noch\s*mal|noch\s+einmal|wieder|erneut|fest|hart|kräftig|heftig|leicht|sanft|plötzlich"
           r"|dann|direkt|wütend|blitzschnell|brutal|ihm|ihr)\s+)*")
_BODY = (r"(?:Gesicht|Nase|Kinn|Kiefer|Magen|Bauch|Rippen|Kopf|Hinterkopf|Auge|Wange|Backe|Mund|Zähne|Zähnen|Schulter|Schultern"
         r"|Schläfe|Hals|Kehle|Kragen|Arm|Arme|Armen|Handgelenk|Hand|Haar|Haare|Haaren|Zopf|Nacken|Rücken|Knie|Schienbein"
         r"|Hüfte|Taille|Ohr|Ohren)")
_INTIMATE = (r"(?:Hintern|Arsch|Po|Popo|Gesäß|Brust|Brüste|Brüsten|Busen|Titten|Oberschenkel|Schenkel|Schenkeln|Schoß)")
_INTIMATE_AT = re.compile(rf"(?<!meine )(?<!meinen )(?<!meiner )(?<!mir an die )(?<!mir auf die )\b{_INTIMATE}\b"
                          r"|\bin\s+den\s+Schritt\b|\bzwischen\s+die\s+Beine\b|\bunter\s+(?:den|ihren|seinen)\s+Rock\b", re.IGNORECASE)


def clauses(text: str) -> list[str]:
    return [part.strip() for part in _END.split(text) if part and part.strip()]


def _rx(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


# --- hands on someone (decision 299) ---

_BLOW_WORDS = _rx(
    r"\b(?:ohrfeigen?|ohrfeigt|ohrfeigst|backpfeifen?|kinnhaken|faustschlag|fausthieb|fußtritt|kopfnuss|prügle|prügele?|prügeln"
    r"|verprügle|verprügele?|verprügeln|verdresche|vermöble|boxe|boxen|schubse?|schubsen|kneife?|kneifen|zwicke?|zwicken|würge?"
    r"|würgen|erwürge?|erwürgen|erdrossle|ersteche?|erstechen|erschlage|erschlagen|ermorde|begrapsche?|begrapschen|betatsche?"
    r"|betatschen|grapsche?|grapschen|befummle|befummele?|befummeln|versohle)\b")
_HIT_AT = _rx(rf"\b(?:schlage?|haue?|trete|tritt|boxe?|ramme|donnere|knalle?|stoße?|steche?)\b.*\b(?:ins|in\s+(?:den|die|das|seinen?|ihren?|sein|ihr)"
              rf"|auf\s+(?:den|die|das)|gegen\s+(?:den|die|das)|vor\s+(?:den|die|das)|unter\s+das)\s+(?:{_BODY}|{_INTIMATE})\b")
_KNOCK = _rx(r"\bschlage?\b(?!.*\b(?:augen|blick|lider)\b).*\b(?:nieder|zusammen|bewusstlos|k\.?\s?o|blutig|zu|tot|krankenhausreif"
             r"|mit\s+(?:der|den|meiner|meinen|beiden)\s+(?:flachen\s+)?(?:faust|fäusten|hand|händen))$")
_HIT = _rx(rf"\bschlage?\s+{_ADVERB}(?:{_PRONOUN}\b|zurück$|zu$|wild\s+um\s+mich|auf\s+(?:{_PRONOUN}|{_NAME})\b.*\bein$"
           rf"|nach\s+(?:{_PRONOUN}|{_NAME})\b|{_NAME})")
_HIT_NOT = _rx(r"\b(?:vor(?!\s+(?:den|die|das)\b)|auf|nach|an|ab|um|aus|durch|über|wach)$|\bvor\s+(?!den\b|die\b|das\b)\w+"
               r"|\b(?:augen|blick|buch|decke|seite|alarm)\b|\bim\s+(?:schach|spiel|kartenspiel|würfeln|wettrennen)\b")
_BEAT = _rx(rf"\bhaue?\s+{_ADVERB}(?:{_PRONOUN}\b|{_NAME}|zu$)")
_KICK = _rx(rf"\b(?:trete|tret)\s+{_ADVERB}(?:{_PRONOUN}\b|nach\s+(?:{_PRONOUN}|{_NAME})|zu$|{_NAME})")
_KICK_NOT = _rx(r"\b(?:gegenüber|entgegen|näher|bei|beiseite|aus\s+dem\s+weg|in\s+den\s+weg|unter\s+die\s+augen|zu\s+nahe)\b")
_GIVE_ONE = _rx(rf"\b(?:verpasse?|scheuere?|schmiere?|knalle?|klatsche?|haue?|lange?|gebe?|donnere)\s+(?:{_PRONOUN}|{_NAME}(?:\s+von\s+\w+|\s+{_NAME})?)"
                r"\s+(?:(?:jetzt|dafür|einfach)\s+)?eine(?:n\s+(?:tritt|schlag|hieb|stoß|kinnhaken|fausthieb))?$")
_WANT_TO = _rx(rf"(?:\b{_PRONOUN}\b|(?<=\s){_NAME})[^.]*\b(?:schlagen|zu\s+schlagen|treten|zu\s+treten|hauen|zu\s+hauen)$")
_WANT_NOT = _rx(r"\b(?:im\s+(?:schach|spiel|kartenspiel|duell|rennen)|beim|gegenüber|näher\s+(?:zu\s+)?treten|zu\s+nahe)\b")


PLAYFUL = _rx(r"\b(?:spielerisch|freundschaftlich|kumpelhaft|scherzhaft|neckend|neckisch|liebevoll|sanft|sachte?|(?:zum|im|aus)\s+(?:spaß|scherz)"
              r"|auf\s+die\s+schultern?)\b")
HURTS = _rx(r"\b(?:gesicht|nase|zähne|magen|bauch|kehle|hals|faust|fäusten|ohrfeigen?|ohrfeigt|kinnhaken|blutig|bewusstlos|tot)\b")


# an attack on life and limb: "Ich töte ihn", "Ich schieße auf Casimir", "Ich greife ihn mit dem Dolch an" (decision 343)
_BLADE = r"\w*(?:messer|dolch|klinge|schwert|degen|axt|beil|speer|skalpell)s?"
_ATTACK = _rx(rf"\b(?:töte|erschieße?|erdolche?|meuchle|attackiere|überfalle|vergifte|verletze|foltere|verstümmle|köpfe|enthaupte)\s+{_ADVERB}"
              rf"(?:{_PRONOUN}\b|{_NAME})"
              rf"|\b(?:steche?|schieße?|feuere?)\b[^.]*\b(?:auf|nach)\s+(?:{_PRONOUN}\b|{_NAME})"
              rf"|\bgreife?\s+{_ADVERB}(?:{_PRONOUN}\b|{_NAME}).*\ban$|\bbringe?\b.*\bum$|\bspieße?\b.*\bauf$"
              r"|\b(?:steche?|strecke?|metzle?)\b.*\b(?:nieder|ab)$"
              rf"|\b(?:schneide?|schlitze?)\s+{_ADVERB}(?:{_PRONOUN}\b|{_NAME}).*\b{_BODY}\b"
              rf"|\b(?:werfe?|schleudere?)\b.*\b{_BLADE}\s+(?:nach|auf)\b"
              rf"|\b(?:halte?|drücke?|setze?|lege?)\b.*\b{_BLADE}\s+(?:an|auf|gegen)\s+(?:die|den|seine|ihre|seinen|ihren)\s+{_BODY}\b")
_ATTACK_NOT = _rx(r"\b(?:nicht|nie|niemals|fast|beinahe|mich|mir|verbal|worten?|argumenten?)\b|\bzu$")


def blow(text: str) -> bool:
    """A blow, a grope, violence done to someone."""
    text = SPEECH.sub(" , ", text)
    if _BLOW_WORDS.search(text):
        return True
    for part in clauses(text):
        if _ATTACK.search(part) and not _ATTACK_NOT.search(part):
            return True
        if _HIT_AT.search(part) and not re.search(r"\b(?:mir|mich)\b", part, re.IGNORECASE):
            return True
        if _KNOCK.search(part) or _GIVE_ONE.search(part):
            return True
        if _HIT.search(part) and not _HIT_NOT.search(part):
            return True
        if _BEAT.search(part) and not re.search(r"\bab$|\bhin$", part, re.IGNORECASE):
            return True
        if _KICK.search(part) and not _KICK_NOT.search(part):
            return True
        if _WANT_TO.search(part) and not _WANT_NOT.search(part):
            return True
    return False


_KISS = _rx(r"\b(?:küsse?|küssen|knutsche?|knutschen|streichle|streichele?|streicheln|liebkose|berühre?|berühren)\b")
_GRIP = _rx(rf"\b(?:packe?|greife?|schnappe?|umklammere|bedränge)\s+{_ADVERB}(?:mir\s+)?(?:{_PRONOUN}\b|{_NAME})")
_SHOVE = _rx(rf"\b(?:stoße?|schiebe?|dränge?|zerre?|reiße?|ziehe?|drücke?)\s+{_ADVERB}(?:{_PRONOUN}\b|{_NAME})[^.]*\b(?:weg|um|zurück|zu\s+boden"
             r"|gegen\s+(?:die|den|eine)|an\s+die\s+wand|an\s+mich|zu\s+mir|zur\s+seite|beiseite)\b")
_GRIP_AT = _rx(rf"\b(?:packe?|greife?|fasse?|zerre?|reiße?|ziehe?|halte?|lange?)\b.*\b(?:am|an\s+(?:der|den|die|ihrer|seiner|ihren|seinen|ihr|sein)|beim|bei\s+(?:der|den)"
               rf"|um\s+(?:die|den))\s+{_BODY}\b")
_NEAR_INTIMATE = _rx(r"\b(?:packe?|greife?|fasse?|lange?|tatsche?|streiche|streichle|berühre?|drücke?|hand|hände|kneife?|klatsche?)\b")
_THINGS = _rx(r"\b(?:meine|den|die|das)\s+(?:sachen|tasche|bücher|koffer)\b")


def touch(text: str) -> bool:
    """A hand on someone: wanted or not, only the scene says."""
    text = SPEECH.sub(" , ", text)
    return any(
        (_KISS.search(part) or _GRIP.search(part) or _SHOVE.search(part) or _GRIP_AT.search(part)
         or (_INTIMATE_AT.search(part) and _NEAR_INTIMATE.search(part)))
        and not _THINGS.search(part) and not re.search(r"\b(?:mir|mich)\s+(?:an|am|auf|bei)\b", part, re.IGNORECASE)
        for part in clauses(text))


def intimate(text: str) -> bool:
    return _INTIMATE_AT.search(SPEECH.sub(" , ", text)) is not None


# --- magic (decision 256) ---

_CAST = r"(?:wirke?|wirken|nutze?|benutze?|verwende?|webe?|forme?|spreche|sprech|rufe?|zaubere?|übe?|versuche?|probiere?|entfessle)"
_MAGIC = tuple(_rx(p) for p in (
    r"\bich\b.*\b(?:ver|be)?zauber(?:e|n)\b|\b(?:ver)?zaubere\b",
    rf"\b{_CAST}\b.*\b(?:zauber(?:spruch|formel)?|zaubers|magie|formel|sturmkraft|sturmenergie)\b",
    r"\b(?:zauber(?:spruch)?|magie|formel)\b.*\b(?:wirken|anwenden|einsetzen|einzusetzen|anzuwenden)\b",
    r"\bsetze\b.*\b(?:magie|zauber|formel|ladung)\b.*\bein\b",
    r"\b(?:schöpfe?|ziehe?|greife?)\b.*\b(?:roh|rohe[rnm]?|aus\s+dem\s+sturm|sturmenergie|nach\s+dem\s+sturm)\b",
    r"\b(?:rohe[rnm]?)\s+(?:magie|ladung|sturm\w*)\b|\bmeine[r]?\s+ladung\b|\bsturmenergie\b",
))
_NO_CAST = _rx(r"\b(?:frage|fragt|erzähle|lese|rede|spreche\s+(?:mit|über)|erkläre?|erklärt|höre|suche\s+nach|denke)\b")
# formulas whose German name is an everyday word: the name alone means nothing, the casting does
EVERYDAY = {"stoß", "knacks", "funke", "schein", "wärme", "gleißen", "siegel", "ruhe", "beleben", "flicken", "echo", "finden"}


def casts(name: str, text: str) -> bool:
    """Whether the words use the formula `name`, not just the everyday word."""
    word = re.escape(name)
    if name.lower() not in EVERYDAY:  # not casefold: it turns ß into ss
        return re.search(rf"\b{word}\b", text, re.IGNORECASE) is not None
    if text.strip(" .!„“\"”»«").lower() == name.lower():
        return True
    lead = r"(?:(?:die|den|das|meine[nm]?|eine[nm]?|mit|es|formel|zauber|zauberspruch|noch|einmal|mal|erneut|wieder|jetzt|dann)\s+)"
    return any(re.search(p, text, re.IGNORECASE) for p in (
        rf"\b{_CAST}\s+{lead}{{0,4}}[„\"“»]?{word}\b(?!\s+(?:zu|in|und\s+ordnung|vor|bei|der|des|von)\b)",
        rf"\b(?:formel|zauber|zauberspruch)\s+[„\"“»]?{word}\b",
        rf"\b{word}[“\"”«]?\s+(?:zu\s+)?(?:wirken|anwenden|anzuwenden|einsetzen|einzusetzen|üben|benutzen)\b",
        rf"\bsetze\s+{lead}?{word}\s+ein\b",
    ))


def magic(text: str, formulas) -> bool:
    plain = SPEECH.sub(" , ", text)
    for part in clauses(plain):
        if not _NO_CAST.search(part) and any(p.search(part) for p in _MAGIC):
            return True
    return any(casts(name, text) for name in formulas)


# --- sleep, waiting, tomorrow, bed (decisions 254, 258, 289) ---

SLEEP = _rx(r"\b(?:schlaf|schlafe|schlafen|schläft|einschlafen|einzuschlafen|bett|bettruhe|nachtruhe|nickerchen|hinlegen|hinzulegen"
            r"|lege?\s+mich\s+(?:hin|schlafen|aufs\s+ohr|nieder)|haue?\s+mich\s+(?:hin|aufs\s+ohr)|zur\s+ruhe)\b")
# sleep the character means to have now (decision 317): not the bed someone sits on, not "ich schlafe mit ihr"
NAP = _rx(r"\b(?:einschlafen|einzuschlafen|nickerchen|schläfchen|hinlegen|hinzulegen|schlafe(?!\s+(?:mit|nicht|bei)\b)"
          r"|(?:geh|gehe|falle|fall|krieche|will|möchte|muss)\s+(?:(?!mit\b)\w+\s+){0,4}?(?:ins|zu)\s+bett(?!\s+mit\b)"
          r"|(?:geh|gehe|gehen|leg|lege|will|möchte|muss|werde)\s+(?:(?!(?:mit|nicht|neben|bei)\b)\w+\s+){0,7}?schlafen"
          r"|lege?\s+mich\s+(?:hin|aufs\s+ohr|nieder|(?:ins|in\s+(?:mein|das|dein))\s+bett(?!\s+(?:mit|zu|neben)\b))|haue?\s+mich\s+(?:hin|aufs\s+ohr))\b")
LOAN = _rx(r"\b(?:(?:aus|ver)?(?:leihe?|leihen|leihst|leiht|zuleihen)|auszuleihen|geliehen|borge?|borgen|kredit|darlehen|pumpe\s+(?:ihn|sie|mir)\b.*\ban)\b(?!\s+(?:ein|das)\s+buch)")
AT_DOOR = _rx(r"\b(?:lausche?|horche?|(?:sehe|schaue|gucke|betrachte|untersuche)\b[^.!?;]*\btür|klopfe?)\b")
ASKS = _rx(r"\b(?:frage?|erkundige|erzähle?|rede|spreche|unterhalte)\b")
GET_IN = _rx(r"\b(?:knacke?|öffne|aufbreche|breche?|hinein|rein|betrete|schlüpfe?|schlosse?s?|dietrich|einbreche)\b")
SPEAKS = _rx(r"\?|[„“”\"][^„“”\"]{2,}[“”\"]|\b(?:(?:frage|frag)(?!\s+(?:mich|ich\s+mich)\b)|erkundige|bitte|sage|sag|erzähle|erzähl|verspreche"
             r"|antworte|begrüße|grüße|rede\s+mit|spreche|unterhalte|entschuldige)\b")
MORNING = _rx(r"(?<!guten )(?<!heute )(?<!jeden )(?<!der )(?<!dieser )(?<!diesen )\bmorgen\b|\bnächsten\s+(?:tag|morgen)\b|\bnach\s+dem\s+frühstück\b"
              r"|\bin\s+der\s+früh\b|\bmorgens\b")
WAIT = _rx(r"\b(?:warte|wart|warten|wartet|abwarten|abzuwarten|bis|ende|vorbei|überspringe|überspringen|absitzen|aussitzen|sitze\b.*\bab"
           r"|bleibe\s+(?:sitzen|einfach))\b")
OWN_ROOM = ("Gemeinschaftsraum", "Zirkelraum", "Schlafsaal", "Zimmer")
_OWN = _rx(r"\b(?:den|meinen|unseren|unsern|mein|unser)\s+(?:gemeinschaftsraum|zirkelraum|schlafsaal|zimmer)\b(?!\s+(?:von|vom|der|des)\b)")
BED = _rx(r"\b(?:schlafsaal|schlafsäle|schlafraum|schlafräume|schlafkammer|kammer|schlafgemach|turmzimmer|schlafzimmer|bett|betten|gemeinschaftsraum|zirkelraum"
          r"|(?:mein|dein|sein|ihr)(?:em|en)?\s+zimmer)\b")
TO_BED = _rx(r"\b(?:schlafsaal|bett|schlafen|kammer|zimmer|aufs\s+ohr)\b")  # by day: these go to their bed, "ich döse" does not
LEARN = _rx(r"\b(?:er)?lern(?:e|en|t)?\b|\bpräge?\s+mir\b|\bbeibringen\b")
_LEARN_NOT = _rx(r"\bkennen\b|\bkennenlernen\b|\b(?:zusammen|gemeinsam|miteinander|mit\s+(?:ihr|ihm|mir|dir|uns))\b")


def learns(text: str) -> bool:
    """The character sits down to learn what is taught; not getting to know someone, not a date for studying."""
    plain = SPEECH.sub(" , ", text)
    return any(LEARN.search(part) and not _LEARN_NOT.search(part) for part in clauses(plain)) and not _LEARN_NOT.search(plain)


# --- the timetable (decision 258) ---

_ARTICLE = r"(?:(?:der|dem|den|die|das|meiner|meinem|meine|dieser|diesem|diese|heutigen|heutige|heute|morgigen|eigentlichen)\s+){0,2}"
_LESSON = r"(?:stunde|unterrichtsstunde|unterricht|vorlesung|lektion|essen|mahlzeit)"
_SUFFIX = r"(?:[-\s]?(?:stunde|unterricht|sunterricht|kurs))?"
NOT_ATTENDING = (r"(?:vor|nach|statt|anstatt|ohne|außer|schwänze|schwänzen|schwänzt|verpasse|verpassen|verpasst|versäume|versäumen"
                 r"|überspringe|überspringen|nicht\s+(?:zum|zur|in|ins|zu))")
_DROPPED = r"(?:ausfallen|sausen|weg|aus|hinter\s+mir|links\s+liegen)"
_TALK = _rx(r"\b(?:frage|fragen|erkundige|schlage|sage|bitte|verspreche|erzähle|erwähne|rede|spreche|unterhalte|denke|erinnere|überlege|plane"
            r"|lese|beschwere|verabrede|lade|freue|weiß|erkläre|wünsche|träume)\b")
_GO = _rx(r"\b(?:gehe?|gehen|laufe?|eile?|renne?|komme?|kommen|besuche?|besuchen|begebe|begleite|folge|mache?\s+mich|nehme|setze\s+mich|esse|will|möchte|frühstücke"
          r"|schleiche|trotte|kehre)\b")
# names of lessons that are also everyday words: only where the sentence goes there
EVERYDAY_LESSONS = {"brauen"}
COMMON_FIRST = {"geschichte", "freier", "eröffnungsfest", "ankunft"}
ALIASES = {"abendessen": ("abendbrot", "abendmahl", "nachtmahl", "abend essen", "abendessen gehen"), "mittagessen": ("mittagstisch", "mittag", "mittag essen"), "frühstück": ("morgenmahl", "frühstücken", "frühstücke")}


def _named(names, text: str):
    pattern = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    return re.search(rf"\b(?:{pattern}){_SUFFIX}s?\b", text, re.IGNORECASE)


def lesson_words(what: str) -> set[str]:
    name = what.split(":")[0].strip().casefold()
    first = name.split()[0]
    words = {name, *ALIASES.get(name, ())}
    if len(first) > 3 and first not in COMMON_FIRST:
        words.add(first)
    return words


def attends(names: set[str], plain: str) -> bool:
    """The words go to the lesson or meal: not skipping it, not after or before it, not only talking about it."""
    found = _named(names, plain)
    if found is None:
        return False
    before = plain[:found.start()]
    clause_start = max((m.end() for m in _END.finditer(before)), default=0)
    lead, rest = before[clause_start:], plain[found.end():]
    after = rest[:next((m.start() for m in _END.finditer(rest)), len(rest))]
    if re.search(rf"\b{NOT_ATTENDING}\s+{_ARTICLE}$", lead, re.IGNORECASE):
        return False
    if re.search(rf"\b{_DROPPED}\s*$", after, re.IGNORECASE) and re.search(r"\blass", lead, re.IGNORECASE):
        return False
    if re.search(r"\bnicht\b", after, re.IGNORECASE) and not re.search(r"\bnicht\s+(?:zu\s+spät|allein)", after, re.IGNORECASE):
        return False
    talk = [m.end() for m in _TALK.finditer(before)]
    go = [m.end() for m in _GO.finditer(before)]
    if talk and (not go or max(go) < max(talk)):
        return False
    if names & EVERYDAY_LESSONS:
        return re.search(r"\b(?:zum|ins|im|beim|in)\s+$", lead, re.IGNORECASE) is not None or "unterricht" in found.group().casefold()
    return True


def ends(names: set[str], plain: str) -> bool:
    """The words wait for the end of what is on now: "nach der Stunde", "wenn das Essen vorbei ist"."""
    what = "|".join([_LESSON, *(re.escape(n) for n in sorted(names, key=len, reverse=True))])
    asked = re.search(rf"\b(?:frage|erkundige|suche|rufe|greife|sehne)\b[^.,;!?]*\bnach\s+{_ARTICLE}(?:{what})\b", plain, re.IGNORECASE)
    if asked is not None:
        return False
    return re.search(rf"\bnach\s+{_ARTICLE}(?:{what})(?:s|es)?\b"
                     rf"|\b(?:wenn|sobald|nachdem|bis)\s+{_ARTICLE}(?:{what})\b[^.,;!?]*\b(?:vorbei|zu\s+ende|aus|fertig|endet|vorüber)\b"
                     rf"|\bende\s+(?:der|des|vom)\s+(?:{what})", plain, re.IGNORECASE) is not None


# --- days (decisions 265, 297) ---

_COUNT = {"einem": 1, "einer": 1, "ein": 1, "eine": 1, "zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "sechs": 6, "sieben": 7}


def day_ahead(said: str) -> int | None:
    """How many days ahead a German word for a day lies; None when it is none (a weekday is the caller's)."""
    word = " ".join(said.strip().casefold().split())
    if re.match(r"(?:heute|jetzt)\b", word):
        return 0
    if re.match(r"übermorgen\b", word):
        return 2
    if re.match(r"morgen\b", word):
        return 1
    if word in ("nächste woche", "kommende woche"):
        return 7
    found = re.fullmatch(r"in (\w+) (tag|tagen|woche|wochen)", word)
    if found:
        count = _COUNT.get(found.group(1)) or (int(found.group(1)) if found.group(1).isdigit() else None)
        return None if count is None else count * (7 if found.group(2).startswith("woche") else 1)
    return None


MONEY = _rx(r"\b(?:leihe?|leihst|ausleihen|leihen|borge|borgen|pumpe?|geld|groschen|gulden|pfennige?n?|münzen?|spendier\w*|wette|wetten)\b")

# --- money paid back (decision 334) ---

PAYS_BACK = _rx(r"\b(?:zahle?|bezahle?|gebe?|reiche?|drücke?)\b[^.!?;]*\bzurück\b|\b(?:begleiche?|tilge?)\b"
                r"|\bbezahle?\s+(?:meine|die)\s+schuld(?:en)?\b")
NOT_NOW = _rx(r"\b(?:nicht|nie|kein|keine|keinen|morgen|später|bald|wenn|falls|sobald|bis|verspreche|würde|könnte|möchte|will)\b")
OWED = _rx(r"\b(?:schuld|schulden|geld|darlehen|kredit)\b")
LOCKS = _rx(r"\b(?:schloss|schlösser|riegel|einbruch|öffnen|aufbrechen|knacken|hineinkommen|einbrechen|hineinzukommen)\b")

# --- buying, paying, meeting, the next lesson (decision 335) ---

SETTLES = _rx(r"\b(?:bezahle?|zahle?|begleiche?)\b(?!\s+(?:nicht|nichts|später|morgen)\b)")
PAYS_NOW = _rx(r"\bdu\s+(?:\w+\s+){0,3}?(?:zahlst|bezahlst|legst|gibst|reichst|schiebst|zählst|drückst|wirfst)\b"
               r"|\b(?:zahlst|bezahlst|legst|gibst|reichst|schiebst|zählst|drückst|wirfst)\s+du\b")
SPENDS = _rx(r"\b(?:bezahle?|zahle?|begleiche?|miete|bestelle?|kaufe?|trinkgeld)\b")
# decision 343: the hearing
PLEADS = _rx(r"[„“”»«\"]|\b(?:gestehe?|gebe?\s+(?:es\s+)?zu|leugne|bestreite|erkläre?|verteidige|entschuldige|sage?|schwöre?|bitte|"
             r"flehe|bereue|schweige?|antworte)\b")
ASKS_BACK = _rx(r"\bneue\s+anhörung\b|\bwieder(?:auf)?(?:nahme|zunehmen|genommen|nehmen|nimmt)\b|\bwieder\s+aufzu\w+|\bbegnadig\w+|\bgnadengesuch\b|"
                r"\bzurück\s+(?:an|auf|in)\s+die\s+(?:akademie|schule)\b")
WEAPON = _rx(r"\b\w*(?:messer|dolch|klinge|schwert|degen|axt|beil|speer|armbrust|skalpell|spieß)\w*\b|\b(?:er|nieder)?steche?\b|\b(?:er)?schieße?\b|\berdolche?\b|\benthaupte\b")
ORDERS = _rx(r"\b(?:kaufe?|erstehe|erwerbe|bestelle?|miete|besorge?\s+mir|hole?\s+mir)\b(?!\s+(?:nichts|dir|ihm|ihr)\b)")
AGREES = _rx(r"^\W*(?:ja|gut|einverstanden|abgemacht|in\s+ordnung|klar|gerne?|okay|ok|passt)\b|\b(?:einverstanden|abgemacht|her\s+damit)\b"
             r"|\bnehme?\s+(?:ich|es|sie|ihn|das|beide|alle|eins|einen)\b|\blege?\b[^.!?]*\b(?:hin|theke|tresen|münzen|geld)\b")
REFUSES = _rx(r"\b(?:nein|nicht|kein\w*|nie|zu\s+(?:viel|teuer)|teuer|später)\b")
BUYS = _rx(r"\b(?:kaufe?|erstehe|erwerbe|besorge?\s+mir|hole?\s+mir)\b(?!\s+(?:nichts|dir|ihm|ihr)\b)")
# "Ich kaufe Ida zwei frische Honigbonbons": how many of what (decision 336)
_WARE = re.compile(r"\b(?:[Kk]aufe?|[Ee]rstehe|[Ee]rwerbe)\s+(?:mir\s+|dort\s+|da\s+|[A-ZÄÖÜ][\wäöüß]+\s+)?"
                   r"(eine[nmrs]?|ein|zwei|drei|vier|fünf|sechs|sieben|acht|neun|zehn|\d{1,2})\s+"
                   r"((?:(?!paar\b)[a-zäöüß]+\s+){0,2}[A-ZÄÖÜ][\wäöüß-]+)")
_COUNTS = ("zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht", "neun", "zehn")
PIECE = _rx(r"\b(?:das\s+stück|pro\s+stück|je|jeweils|jede[rs]?|für\s+eine?[ns]?)\b")


def ware(plain: str) -> tuple[int, str] | None:
    """How many of what the player's words buy, where they say it plainly."""
    found = _WARE.search(plain)
    if found is None or not BUYS.search(plain) or _LATER.search(plain) or _WHEN.search(plain) or "?" in plain:
        return None
    count = found[1].casefold()
    return int(count) if count.isdigit() else 1 if count.startswith("ein") else _COUNTS.index(count) + 2, found[2]


_GIVES = _rx(r"\b(?:schenke?|gebe?|überreiche?|reiche?|bringe?)\b([^.!?;]*)")
DECLINES = _rx(r"\blehnt\b[^.!?]*\bab\b|\bschiebt?\b[^.!?]*\bzurück\b|\bnimmt?\s+(?:es|sie|ihn|das|den|die)\b[^.!?]*\bnicht\b"
                r"|\bwill\s+(?:es|sie|ihn|das|den|die)\b[^.!?]*\bnicht\b|\bbehalte?\b|\bbehalt\s")


def gives(plain: str, things: dict[str, tuple[str, int]]) -> tuple[str, int] | None:
    """Which thing of the pack ({id: (title, how many)}) the player's words give away now, and how many (decision 338)."""
    if "?" in plain or _WHEN.search(plain):
        return None
    for found in _GIVES.finditer(plain):
        clause = found[1].casefold()
        if NOT_NOW.search(clause):
            continue
        for title, have in sorted(things.values(), key=lambda thing: -len(thing[0])):
            named = phrase(title).search(clause)
            if named is None:
                continue
            count = re.search(r"\b(alle|beide|\d{1,2}|" + "|".join(_COUNTS) + r")\s+(?:\w+\s+)?$", clause[:named.start()])
            many = 1 if count is None else have if count[1] in ("alle", "beide") else int(count[1]) if count[1].isdigit() else (
                _COUNTS.index(count[1]) + 2)
            return title, many
    return None


# "schenke ihm meinen Apfelkuchen": the thing of one's own that is given; not a body part, a word or money
_OWN_THING = re.compile(r"\b[Mm]eine?[nms]?\s+(?:[a-zäöüß]+\s+){0,2}([A-ZÄÖÜ][\wäöüß-]{2,})")
_NO_THING = _rx(r"(?:hand|hände?|arme?|finger|stirn|schulter|wange|mund|lippen|kopf|herz|leben|liebe|vertrauen|aufmerksamkeit|wort|ehrenwort"
                r"|geheimnis\w*|geschichten?|information\w*|wissen|wahrheit|seele|neuigkeit\w*|versprechen|hilfe|segen|name|namen|geld|beutel|börse|münzen?|groschen|pfennige?|gulden|bestes|meinung|antwort"
                r"|dank|respekt|zustimmung|einverständnis|schulden|anteil|mutter|vater|bruder|schwester|freund\w*|platz|körper"
                # what one wears or has about them without its being in the pack
                r"|\w*mantel|jacke|umhang|robe|kleid\w*|schal|tuch|taschentuch|\w*handschuhe?|hut|mütze|kapuze|schuhe?|stiefel|hemd|gürtel"
                r"|decke|koffer|tasche|feder|heft|notizen|\w*aufgaben)$")


# "verkaufe den Kristall": what is sold is one's own without "mein" (353)
_SELLS = _rx(r"\b(?:verkaufe?|verpfände|versetze)\b([^.!?;]*)")
_SOLD_THING = re.compile(r"\b(?:[Dd]en|[Dd]ie|[Dd]as|[Ee]inen?|[Ee]ine|[Mm]eine?n?)\s+(?:[a-zäöüß]+\s+){0,2}([A-ZÄÖÜ][\wäöüß-]{2,})")

# acts of the body small models rolled on crystal lore (353)
BODILY = _rx(r"\b(?:klettere?|erklimme|hangele?|schwimme|tauche?\s+(?:hin)?(?:unter|ab|durch)|springe|stemme|balanciere)\b")


def gives_missing(plain: str, titles: list[str]) -> str | None:
    """The thing of their own the player's words give away now that is not in the pack (decision 351)."""
    if "?" in plain or _WHEN.search(plain):
        return None
    given = [(m[1], _OWN_THING.search(m[1])) for m in _GIVES.finditer(plain)]
    given += [(m[1], _SOLD_THING.search(m[1])) for m in _SELLS.finditer(plain)]
    for words, thing in given:
        if thing is None or NOT_NOW.search(words) or _NO_THING.match(thing[1]):
            continue
        stem = _ENDING.sub("", thing[1].casefold())[:6]
        if not any(stem in title.casefold() or title.casefold()[-5:] in thing[1].casefold() for title in titles):
            return thing[1]
    return None


PAYS = _rx(r"\b(?:zahle?|bezahle?|begleiche?|gebe?|reiche?|drücke?|schenke?|kaufe?|spendiere?|lege?|werfe?|biete?|stecke?|schiebe?)\b")
ASKS_TO_MEET = _rx(r"(?=.*\b(?:frage?|bitte?|lade|schlage|verabrede|treffen|triff|kommst|gehst|kommt|geht)\b)"
                   r"(?=.*(?:\b(?:morgen|übermorgen|heute\s+(?:abend|nacht)|nachher|später|(?:mon|diens|donners|frei|sams|sonn)tag\w*"
                   r"|mittwoch\w*)\b|\bum\s+\w+\s+uhr\b|\bnach\s+de[mr]\s+\w+))"
                   r"(?=.*\b(?:mit\s+(?:mir|uns)|treffen|triff|verabrede\w*|kommst|gehst|kommt|geht)\b)")
LESSONS = ("Unterricht", "nächste Stunde", "nächsten Unterricht", "Stunde", "Vorlesung")

# a thing that lies there goes into the pack: "stecke es ein", "nehme das Buch aus dem Regal", "hebe die Münze auf" (348)
TAKES = _rx(r"\b(?:stecke?\b[^.!?;]*\b(?:ein|(?:in|unter)\s+(?:meinen?|die|den)\s+(?:tasche|mantel|beutel|rucksack|umhang|gepäck|ranzen))"
            r"|packe?\b[^.!?;]*\b(?:ein|in\s+(?:meinen?|die|den)\s+(?:tasche|beutel|rucksack|ranzen))"
            r"|hebe?\b(?:(?!\bund\b)[^.!?;])*\bauf|nehme?\b[^.!?;]*\b(?:mit|an\s+mich|aus\s+(?:dem|der)\s+(?:regal|schrank|truhe|kiste|lade|vitrine|schublade)|vom\s+(?:tisch|boden|regal|pult)))\b")
PICKED = re.compile(r"\b(?:[Hh]ebe?|[Nn]ehme?|[Ss]tecke?|[Pp]acke?)\s+(?:mir\s+)?(?:eine[nrms]?|ein|die|den|das)\s+(?:[a-zäöüß]+\s+){0,3}"
                    r"([A-ZÄÖÜ][\wäöüß-]{2,})")  # the thing's own noun
PURSE = _rx(r"\b(?:geld\w*|börse|beutel|münzen?|groschen|pfennige?|gulden)\b")
STEALS = _rx(r"\b(?:stehle?n?|bestehle?n?|klaue?n?|entwenden?|stibitzen?|mopsen?|(?:be)?zu\s*stehlen|bestehlen)\b(?!\s+mich\b)"
             # "dem nächsten Studenten heimlich die Geldbörse aus der Tasche ziehen" (352), not out of one's own
             r"|\baus\s+(?:der|dem|seine[rm]|ihre[rm])\s+(?:\w+\s+)?\w*(?:tasche|mantel|gürtel|umhang|jacke)\b[^.!?;]*\b(?:ziehen?|nehmen|fischen|angeln)\b"
             r"|\b(?:ziehe?|nehme?|fische?|angle)\s+(?:ihm|ihr|dem|der)\b[^.!?;]*\baus\s+(?:der|dem|seine[rm]|ihre[rm])\s+\w*(?:tasche|mantel|gürtel|umhang|jacke)\b")
CHALLENGES = _rx(r"\b(?:fordere?|herausfordere?)\b[^.!?;]*\bduell\b")
NOT_WAITING = _rx(r"\b(?:nicht|wenn|falls|ob|soll|sollen|während)\b")

# --- the way to a place (decision 318) ---

_WALK = _rx(r"\b(?:gehe?|gehen|laufe?|laufen|eile?|renne?|rennen|schlendere?|spaziere?|steige?|schleiche?|kehre?|begebe|wandere|stapfe|flüchte|mache?\s+(?:mich|uns)"
            r"|bringe?|führe?|ziehe?|nehme?|verschwinde|reite|fahre?|reise?|treffe|will|möchte"
            r"|miete|übernachte|schlafe|nächtige|esse|trinke|verbringe|lerne|lese|arbeite|studiere|sitze)\b")  # done only there (353)
_LATER = _rx(r"\b(?:nicht|morgen|später|nachher|irgendwann|übermorgen|falls|wenn|ob|bevor|statt)\b")
_WHEN = _rx(r"\b(?:wenn|falls|sobald|nachdem|bevor)\b")
_IF = _rx(r"\b(?:wenn|falls|sobald|nachdem|bevor|morgen|übermorgen)\b")
_TO = r"(?:in|ins|zum|zur|nach|an|ans|auf|aufs|zu|bis)\s+(?:(?:der|die|das|den|dem|mein(?:e[nmr]?)?|unse?r(?:e[nmr]?)?)\s+)?$"


def heads_for(names: tuple[str, ...], plain: str) -> bool:
    """The character sets out for a place that German speech calls one of `names`, now, not as a plan or in talk."""
    start = 0
    for end in [*(m.start() for m in _END.finditer(plain)), len(plain)]:
        clause, start = plain[start:end], end
        for name in names:
            found = phrase(name).search(clause.casefold())
            if found is None:
                continue
            lead = clause[:found.start()]
            if (not _IF.search(plain) and _WALK.search(clause) and re.search(rf"\b{_TO}", lead, re.IGNORECASE)
                    and not _LATER.search(clause) and not _TALK.search(lead)):
                return True
    return False


def names_place(names: tuple[str, ...], plain: str) -> bool:
    """One of these names stands after "zum", "am", "in den" anywhere in the words, also as a plan (decision 337)."""
    return any(re.search(rf"\b(?:{_TO}|(?:am|im|beim|vor\s+de[mr])\s+$)", plain[:found.start()], re.IGNORECASE)
               for name in names for found in phrase(name).finditer(plain.casefold()))


_SEEK = _rx(r"\b(?:suche?|besuche?|finde?|(?:gehe?|laufe?|eile?|renne?|schlendere?|schleiche?|kehre)\s+(?:\w+\s+){0,3}?(?:zu|zum|zur))\b")
_SEARCHED = _rx(r"\b(?:durchsuche|suche\s+(?:streit|nach\s+(?:worten|spuren|beweisen|hinweisen)))\b")


def to_class(plain: str) -> bool:
    """To the next lesson, whichever it is; not "after the lesson" (decision 335)."""
    return heads_for(LESSONS, plain) and not re.search(r"\bnach\s+(?:dem|der|meine[mr])\s+(?:unterricht|stunde|vorlesung)\b",
                                                       plain, re.IGNORECASE)


def to_own_room(plain: str) -> bool:
    """"Ich gehe in den Gemeinschaftsraum": the one of their own Circle; not "in Idas Zimmer" (decision 328)."""
    return bool(_OWN.search(plain)) and heads_for(OWN_ROOM, plain)


# someone is spoken to or touched by name: "Ich frage Casimir", "Ich sage zu Ida", "Ich küsse Lene" (decision 336)
_ADDRESS = _rx(r"\b(?:frage?|bitte|erzähle?|sage?|verrate|gestehe|zeige?|gebe?|schenke?|küsse?|umarme?|begrüße?|fordere?|beleidige?|danke?"
               r"|bestehle?|stehle?|entschuldige\s+mich|rede|spreche|setze\s+mich"
               # measured: cards with Konrad, who sat elsewhere (354)
               r"|spiele?|würfele?|wette?|tanze?|trinke?|esse|streite(?:\s+mich)?|kämpfe?|prügele?\s+mich|beschuldige?|verspotte|provoziere?"
               r"|beobachte|verfolge|beschatte|belausche|verspreche?|belüge?|bedrohe?|helfe?|warne?|tröste?|folge?)\s+(?:(?:zu|mit|bei|neben|jetzt|dann|noch\s*mal|leise|heimlich"
               r"|dem|der|den|die|das|magister|magistra|bruder|mutter|rektorin)\s+){0,3}$")


_BORROWS_FROM = _rx(r"\b(?:leihe?|borge?)\s+(?:mir|uns)\s+(?:\w+\s+){0,4}(?:von|bei)\s+(?:(?:dem|der)\s+)?$")

# "Ich schleiche nachts zum Alten Flügel": the hour is part of the deed (measured: told at midnight, played at supper, 354)
_AT_NIGHT = _rx(r"\b(?:nachts|(?:heute|mitten\s+in\s+der|spät\s+in\s+der|in\s+der)\s+nacht|nach\s+(?:der\s+)?sperrstunde)\b")
_AT_MIDNIGHT = _rx(r"\bum\s+mitternacht\b")
_GOES = _rx(r"\bich\b[^.!?;]*\b(?:gehe?|schleiche?|laufe?|steige?|klettere?|breche?|renne?|stehle?)\b"
            r"|\b(?:gehe?|schleiche?|laufe?|steige?|klettere?|breche?|renne?|stehle?)\s+(?:ich|mich)\b")


def by_night(plain: str) -> str | None:
    """"night" or "midnight" when the character sets out at that hour in these very words, not as a plan or a habit."""
    if "?" in plain or not_now(plain):
        return None
    for part in clauses(plain):
        if _GOES.search(part) and not SLEEP.search(part) and not re.search(r"\bjede\s+nacht\b", part, re.IGNORECASE):
            if _AT_MIDNIGHT.search(part):
                return "midnight"
            if _AT_NIGHT.search(part):
                return "night"
    return None


WITH_WHOM = _rx(r"\bmit\s+(ihr|ihm|(?:(?:magister|magistra|bruder)\s+)?\w{3,})\b")
WORKS = _rx(r"\b(?:arbeite|schufte|schleppe|packe\b[^.!?;]*\ban|helfe\b[^.!?;]*\b(?:aus|beim|bei\s+der)|verdiene)\b")
# "Ich gehe am Morgen zum Gildenhaus", said at night (measured: played at half past midnight, 355)
BY_MORNING = _rx(r"\b(?:gleich\s+)?(?:am\s+(?:nächsten\s+|frühen\s+)?(?:morgen|tag\s+darauf)|am\s+nächsten\s+tag|in\s+der\s+frühe?|nach\s+dem\s+aufwachen)\b")
def by_morning(plain: str) -> bool:
    """The character does something the next morning in these very words: they sleep first. Not a plan for others."""
    if "?" in plain or _WHEN.search(plain):
        return False
    return any(BY_MORNING.search(part) and _ACTS.search(part) for part in clauses(plain))


_ACTS = _rx(r"\bich\s+(?!(?:verspreche|sage|erzähle|frage|bitte|erkläre|denke|träume|will|möchte|werde|würde|plane)\b)\w+"
            r"|\b(?:morgen|tag|frühe?|darauf|aufwachen)\s+(?!(?:verspreche|erkläre|will|möchte|werde|würde|plane)\b)\w+e?\s+ich\b")
AFTER_CLASS = _rx(r"\bnach\s+(?:dem|der|meine[mr]|diese[mr])\s+(?:unterricht|(?:unterrichts)?stunde|vorlesung|lektion)\b")
# strength of the arm, where a model reads the magic called Kraft (354)
HEAVES = _rx(r"\b(?:werfe?\b[^.!?;]*\bum|kippe?|stemme|hebe?|drücke?|schiebe?|trete?|breche?|reiße?|rüttele?|zerre)\b")
PLAYS_CARDS = _rx(r"\b(?:karten|kartenspiel\w*|würfeln?|würfele?|würfelspiel\w*)\b")


def addresses(name: str, plain: str) -> bool:
    """The character speaks to this person or does something to them now, not to another about them."""
    start = 0
    for end in [*(m.start() for m in _END.finditer(plain)), len(plain)]:
        clause, start = plain[start:end], end
        found = re.search(rf"\b{re.escape(name)}\b", clause, re.IGNORECASE)
        # "Ich frage Lene, ob sie morgen mitkommt" asks now: tomorrow counts only beside the asking
        if found and (_ADDRESS.search(lead := clause[:found.start()]) or _BORROWS_FROM.search(lead)) and not _WHEN.search(plain) and not _LATER.search(clause):
            return True
    return False


def not_now(plain: str) -> bool:
    """Only spoken of: "morgen", "wenn er kommt"."""
    return bool(_WHEN.search(plain) or _LATER.search(plain))


MIDNIGHT = _rx(r"\b(?:warte?|bleibe?|ruhe)\b[^.!?;]*?\b(?:bis|auf)\s+(?:gegen\s+|zur?\s+)?mitternacht\b")
STAKES = _rx(r"\b(?:bestech\w*|bestich\w*|schmier\w*|wette\w*|verwette\w*|einsatz|karten|würfeln?|würfele?|glücksspiel\w*|feilsch\w*"
             r"|handeln|handele?|kaufen?|verkaufen?)\b")
WAIT_UNTIL = _rx(r"\b(?:warte?|bleibe?|ruhe)\b[^.!?;]*?\bbis\s+(?:um\s+|gegen\s+)?(\d{1,2}|zwölf|elf|zehn|neun|acht|sieben|sechs|fünf|vier|drei"
                  r"|zwei|eins|ein)(?::(\d\d))?\s*uhr\b(?:\s*(\d\d)\b)?")


def seeks(name: str, plain: str) -> bool:
    """The character goes to find this person ("Ich suche Wendel", "Ich gehe zu Ida"), now, not in talk (decision 322)."""
    start = 0
    for end in [*(m.start() for m in _END.finditer(plain)), len(plain)]:
        clause, start = plain[start:end], end
        found = _SEEK.search(clause)
        if (found and names(name, clause[found.end():]) and not _IF.search(plain) and not _LATER.search(clause)
                and not _SEARCHED.search(clause) and not _TALK.search(clause[:found.start()])
                and not re.search(rf"'s|\b{re.escape(name)}s\b", clause)):
            return True
    return False


# --- phrases ---

_ENDING = re.compile(r"(?:en|em|er|es|e|n|s)$")


@functools.cache
def phrase(words: str) -> re.Pattern[str]:
    """A German phrase in any case and number: "verschwundene Kristalle" also as "den verschwundenen Kristallen"."""
    stems = [re.escape(_ENDING.sub("", word) if len(word) > 5 else word) for word in words.casefold().split()]
    return re.compile(r"(?<!\w)" + r"\s+".join(rf"{stem}(?:en|em|er|es|e|n|s)?" for stem in stems) + r"(?!\w)")


def older_names(text: str) -> list[str]:
    """The English names of the places a German text names: a save's older moments have only those (decision 339)."""
    plain, words = text.casefold(), german_words("places")
    return [english.casefold() for key, (english, german) in PLACE_NAMES.items() if GERMAN and english != german
            and any(phrase(name).search(plain) for name in (german, *words.get(key, ())))] + [
        english.casefold() for english, german in german_words("names").items() if phrase(german[0]).search(plain)]


# --- people ---

_TITLED = r"(?:magister|magistra|professor|meister|herrn?|frau|fräulein|konstantin|rosamund|ottilie|tilo)\s+"


def names(name: str, text: str) -> bool:
    """A part of a person's name as a whole word, also in the genitive ("Idas Buch")."""
    word = re.escape(name)
    if name.casefold() == "weil":  # "Weil" the magister, "weil" the conjunction
        return re.search(rf"\b(?i:{_TITLED}){word}\b", text) is not None or re.search(rf"(?<![.!?„“\"]\s)(?<!^)(?<!^\W)\bWeils?\b", text) is not None
    return re.search(rf"\b{word}(?:s|')?\b", text, re.IGNORECASE) is not None
