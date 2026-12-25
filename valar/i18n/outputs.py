"""German versions of the player-facing strings (decision 307): English as the code writes it -> German."""

DE: dict[str, str] = {
    # cli: command help
    """Commands:
  look                          look around (not a turn)
  status                        character, time and open check (not a turn)
  go PLACE                      to a connected place, e.g. go Sturmhagen
  inspect THING                 what the character knows about something here (not a turn)
  examine THING                 a check to learn more, e.g. examine Glasgrund
  gather THING                  a check to gather something, e.g. gather Sturmkappe
  meet TEMPLATE NAME DESCRIPTION
                                speak to a new NPC, e.g. meet Bauer "Grete Müller" Old farmer with a basket
  talk NPC                      talk to an NPC here, e.g. talk Grete
  note [rumor] TEXT             note a soft fact, e.g. note rumor The moor is haunted
  notes                         noted facts and rumors (not a turn)
  page TEMPLATE TITLE TEXT      new campaign page, TEMPLATE: wissen, brauch, ereignis, tier, pflanze,
                                heilkraut, seltenes-kraut; e.g. page heilkraut "Graue Minze" Text …
  try SKILL LEVEL DURATION REASON
                                open a check, e.g. try Klingenwaffen 3 hour He breaks the door open
                                SKILL: name or SKILL-101; names with spaces in quotes
                                LEVEL: 1 to 7, DIFF-03 or easy, average, hard, extreme …
                                DURATION: moment, hour, halfday
  contest SKILL NPC DURATION REASON
                                opposed check against an NPC here, e.g. contest Schleichen Jost moment
                                Past him; the NPC rolls, their total is the DC
  roll NUMBER                   enter your own d20 roll, 1 to 20
  sleep                         sleep until 6 o'clock, at most 12 hours
  raise ATTRIBUTE [POINTS]      spend attribute points from the pool, e.g. raise STR or raise STR 2
  scarce THING LEVEL DURATION REASON
                                narrated scarcity here: LEVEL scarce or gone, DURATION day, week, month;
                                e.g. scarce Blutwurz gone week The herb woman has picked it all
  deliver [QUEST]               turn in a quest; without a name the only active one
  search QUESTION               look it up in the wiki, a few sections (not a turn)
  context [INPUT]               show what the model would get this turn (not a turn)
  help                          this overview
  quit                          quit; the game stays in the file
The old German command words (schau, gehe, wurf, hilfe, ende …) still work.""":
    """Befehle:
  schau                         umsehen (kein Zug)
  status                        Figur, Uhrzeit und offene Probe (kein Zug)
  gehe ORT                      zu einem verbundenen Ort, z. B. gehe Sturmhagen
  betrachte DING                was die Figur über etwas hier weiß (kein Zug)
  untersuche DING               eine Probe, um mehr zu erfahren, z. B. untersuche Glasgrund
  sammle DING                   eine Probe, um etwas zu sammeln, z. B. sammle Sturmkappe
  triff VORLAGE NAME BESCHREIBUNG
                                eine neue Person ansprechen, z. B. triff Bauer "Grete Müller" Alte Bäuerin mit Korb
  rede PERSON                   mit einer Person hier reden, z. B. rede Grete
  notiere [gerücht] TEXT        eine weiche Tatsache notieren, z. B. notiere gerücht Im Moor spukt es
  notizen                       notierte Tatsachen und Gerüchte (kein Zug)
  seite VORLAGE TITEL TEXT      neue Kampagnenseite, VORLAGE: wissen, brauch, ereignis, tier, pflanze,
                                heilkraut, seltenes-kraut; z. B. seite heilkraut "Graue Minze" Text …
  versuche FERTIGKEIT SCHWIERIGKEIT DAUER GRUND
                                eine Probe ansagen, z. B. versuche Klingenwaffen 3 stunde Er bricht die Tür auf
                                FERTIGKEIT: Name oder SKILL-101; Namen mit Leerzeichen in Anführungszeichen
                                SCHWIERIGKEIT: 1 bis 7, DIFF-03 oder leicht, durchschnitt, schwer, extrem …
                                DAUER: augenblick, stunde, halbtag
  vergleiche FERTIGKEIT PERSON DAUER GRUND
                                Vergleichsprobe gegen eine Person hier, z. B. vergleiche Schleichen Jost augenblick
                                An ihm vorbei; die Person würfelt, ihr Ergebnis ist der SG
  wurf ZAHL                     deinen eigenen W20-Wurf eintragen, 1 bis 20
  schlafe                       bis 6 Uhr schlafen, höchstens 12 Stunden
  steigere ATTRIBUT [PUNKTE]    Attributpunkte aus dem Vorrat ausgeben, z. B. steigere STR oder steigere STR 2
  knapp DING GRAD DAUER GRUND   erzählte Knappheit hier: GRAD knapp oder weg, DAUER tag, woche, monat;
                                z. B. knapp Blutwurz weg woche Die Kräuterfrau hat alles gepflückt
  abgeben [QUEST]               eine Quest abgeben; ohne Namen die einzige aktive
  suche FRAGE                   im Wiki nachschlagen, ein paar Abschnitte (kein Zug)
  kontext [EINGABE]             zeigen, was das Modell in diesem Zug bekäme (kein Zug)
  hilfe                         diese Übersicht
  ende                          beenden; das Spiel bleibt in der Datei
Die englischen Befehlswörter (look, go, roll, help, quit …) gehen ebenso.""",
    """With a game master: write freely what your character does or says. The model picks the action, the code
decides the consequences, the model narrates. You roll checks yourself: roll NUMBER.
Without ! these stay commands: look, status, notes, help, quit, roll NUMBER. Any other command needs !, e.g. !go Sturmhagen
(without narration).""":
    """Mit Spielleiter: Schreib frei, was deine Figur tut oder sagt. Das Modell wählt die Aktion, der Code
bestimmt die Folgen, das Modell erzählt. Proben würfelst du selbst: wurf ZAHL.
Ohne ! bleiben diese Befehle: schau, status, notizen, hilfe, ende, wurf ZAHL. Jeder andere Befehl braucht !, z. B. !gehe Sturmhagen
(ohne Erzählung).""",
    # cli: input errors
    "Unknown {what}: {word}.": "{what} unbekannt: {word}.",
    "place": "Ort",
    "thing": "Ding",
    "template": "Vorlage",
    "skill": "Fertigkeit",
    "attribute": "Attribut",
    "starting kit": "Startausrüstung",
    "character": "Figur",
    "Cannot read the input: {error}": "Die Eingabe ist nicht lesbar: {error}",
    "Where to? For example: go Sturmhagen": "Wohin? Zum Beispiel: gehe Sturmhagen",
    "What? For example: {command} Glasgrund": "Was? Zum Beispiel: {command} Glasgrund",
    "meet needs TEMPLATE NAME DESCRIPTION, e.g. meet Bauer \"Grete Müller\" Old farmer": "triff braucht VORLAGE NAME BESCHREIBUNG, z. B. triff Bauer \"Grete Müller\" Alte Bäuerin",
    "Who with? For example: talk Grete": "Mit wem? Zum Beispiel: rede Grete",
    "What? For example: note rumor The moor is haunted": "Was? Zum Beispiel: notiere gerücht Im Moor spukt es",
    "What for? For example: search What does a bed for the night cost": "Wonach? Zum Beispiel: suche Was kostet ein Bett für die Nacht",
    "page needs TEMPLATE TITLE TEXT, e.g. page heilkraut \"Graue Minze\" Grows by the stream": "seite braucht VORLAGE TITEL TEXT, z. B. seite heilkraut \"Graue Minze\" Wächst am Bach",
    "try needs SKILL LEVEL DURATION REASON.": "versuche braucht FERTIGKEIT SCHWIERIGKEIT DAUER GRUND.",
    "Unknown duration {word}: moment, hour or halfday.": "Unbekannte Dauer {word}: augenblick, stunde oder halbtag.",
    "contest needs SKILL NPC DURATION REASON.": "vergleiche braucht FERTIGKEIT PERSON DAUER GRUND.",
    "raise needs ATTRIBUTE and optionally POINTS, e.g. raise STR 2": "steigere braucht ATTRIBUT und wahlweise PUNKTE, z. B. steigere STR 2",
    "scarce needs THING LEVEL DURATION REASON.": "knapp braucht DING GRAD DAUER GRUND.",
    "LEVEL: scarce or gone; DURATION: day, week or month.": "GRAD: knapp oder weg; DAUER: tag, woche oder monat.",
    "Roll: a whole number from 1 to 20, e.g. roll 14": "Wurf: eine ganze Zahl von 1 bis 20, z. B. wurf 14",
    "Which quest? For example: deliver guild_shard_order": "Welche Quest? Zum Beispiel: abgeben guild_shard_order",
    "Unknown command {word}.": "Unbekannter Befehl {word}.",
    "Unknown level {word}: 1 to 7, DIFF-03 or easy, hard …": "Unbekannte Schwierigkeit {word}: 1 bis 7, DIFF-03 oder leicht, schwer …",
    " Still locked: {names}.": " Noch gesperrt: {names}.",
    # cli: session
    "You speak with {name} ({template}). {description}": "Du sprichst mit {name} ({template}). {description}",
    "(The game state was out of date; read it again.)": "(Der Spielstand war veraltet und wurde neu gelesen.)",
    "Day {day}, {time}": "Tag {day}, {time}",
    " (in {place})": " (in {place})",
    "Here: {names}": "Hier: {names}",
    "People: {name} ({template}): {description}": "Leute: {name} ({template}): {description}",
    "Ways:": "Wege:",
    "none": "keine",
    "Landscape: {names}": "Landschaft: {names}",
    "Region: {name}": "Region: {name}",
    "You know: {fact}": "Du weißt: {fact}",
    "Found here:": "Hier zu finden:",
    ", gatherable": ", sammelbar",
    "common": "häufig",
    "uncommon": "gelegentlich",
    "rare": "selten",
    "very rare": "sehr selten",
    "Nothing found.": "Nichts gefunden.",
    ", left out: {keys}": ", weggelassen: {keys}",
    "({tokens} of {budget} tokens of world knowledge{dropped})": "({tokens} von {budget} Tokens Weltwissen{dropped})",
    "Rumor": "Gerücht",
    "Fact": "Tatsache",
    "Nothing noted yet.": "Noch nichts notiert.",
    "That is not here.": "Das gibt es hier nicht.",
    # cli: status
    "{name} · Level {level} · {place}": "{name} · Stufe {level} · {place}",
    "Money: {money}": "Geld: {money}",
    "Attributes: {values}": "Attribute: {values}",
    "Keepsake: {item}": "Andenken: {item}",
    "Background: {story}": "Hintergrund: {story}",
    "Exhaustion: {name} ({hours} h awake)": "Erschöpfung: {name} ({hours} h wach)",
    " · Weather: {weather}": " · Wetter: {weather}",
    " · Malus {malus} on checks": " · Malus {malus} auf Proben",
    "Circle: {name}": "Zirkel: {name}",
    "Circle Cup: {standings}": "Zirkelpokal: {standings}",
    "Charge: {charge} of {cap}": "Ladung: {charge} von {cap}",
    " · Storm-burn: −{burn} until you sleep": " · Sturmbrand: −{burn}, bis du schläfst",
    " · Frost-marks: {marks}": " · Frostmale: {marks}",
    "{name} ({effect}, {cost} charge): mastery {mastery}": "{name} ({effect}, {cost} Ladung): Meisterschaft {mastery}",
    "Taught here now: {names}": "Hier gerade gelehrt: {names}",
    "Attribute points in the pool: {points}": "Attributpunkte im Vorrat: {points}",
    " · ticks given this scene": " · in dieser Szene schon Striche bekommen",
    "{name} {value} ({ticks} ticks)": "{name} {value} ({ticks} Striche)",
    "Pack: {items}": "Gepäck: {items}",
    "Quest {quest}: {state}": "Quest {quest}: {state}",
    "active": "aktiv",
    "done": "erledigt",
    # cli: results of a turn (lines the page sorts by their English start stay English, see webview.CONSEQUENCE_LABELS)
    ", +{points} skill point": ", +{points} Fertigkeitspunkt",
    ": succeeds without a roll": ": gelingt ohne Wurf",
    " {outcome}, {ticks} ticks{ups}": " {outcome}, {ticks} Striche{ups}",
    "critical success": "kritischer Erfolg",
    "success": "Erfolg",
    "near miss": "knapp daneben",
    "failure": "Fehlschlag",
    "fumble": "Patzer",
    "{attribute} rises by {points} to {value}.": "{attribute} steigt um {points} auf {value}.",
    "Handed over: {quantity} {item}": "Abgegeben: {quantity} {item}",
    "Circle points: {points} for {circle}": "Zirkelpunkte: {points} für {circle}",
    "Detention": "Nachsitzen",
    "Hearing": "Anhörung",
    "Verdict: acquitted": "Urteil: freigesprochen",
    "Verdict: probation": "Urteil: Bewährung",
    "Verdict: expelled": "Urteil: der Akademie verwiesen",
    "you are acquitted": "du wirst freigesprochen",
    "you may stay, on probation for {days} days": "du darfst bleiben, auf Bewährung für {days} Tage",
    "you are taken back, on probation for {days} days": "du wirst wieder aufgenommen, auf Bewährung für {days} Tage",
    "you stay expelled": "du bleibst verwiesen",
    "you are expelled and leave Sturmfels today": "du wirst verwiesen und verlässt Sturmfels noch heute",
    "Defend yourself before the Rector": "Verteidige dich vor der Rektorin",
    "Ask the Rector to be taken back": "Bitte die Rektorin um Wiederaufnahme",
    "Slip into {place} unseen": "Schleiche dich ungesehen nach {place}",
    "you are caught and put on the ferry to {place}": "du wirst erwischt und auf die Fähre nach {place} gesetzt",
    "attacked {names} with a blade": "hat {names} mit einer Waffe angegriffen",
    "injured {names} badly": "hat {names} schwer verletzt",
    "caused the death of {names}": "hat den Tod von {names} verschuldet",
    "laid hands on {names}": "ist gegen {names} handgreiflich geworden",
    "was caught stealing": "wurde beim Stehlen erwischt",
    "Appointment": "Termin",
    "{kind}: day {day}, {time}, {place}": "{kind}: Tag {day}, {time}, {place}",
    "Kept: {what}": "Wahrgenommen: {what}",
    "Missed: {what}": "Versäumt: {what}",
    "Storm-burn: {label}": "Sturmbrand: {label}",
    "{attribute} −{points}, for good": "{attribute} −{points}, für immer",
    # queries: what is expected of the character, the price of magic
    "now": "jetzt",
    "now, since {time}": "jetzt, seit {time}",
    "at {time}": "um {time}",
    " with {who}": " mit {who}",
    "Curfew: be in your common room": "Nachtruhe: ab in deinen Gemeinschaftsraum",
    "raw, without a formula: one step harder": "roh, ohne Formel: eine Stufe schwerer",
    "Draws {cost} charge ({how})": "Kostet {cost} Ladung ({how})",
    "; you hold {charge}: overdrawing risks storm-burn": "; du hast {charge}: Überziehen riskiert Sturmbrand",
    # journal: report kinds and the log
    "Error": "Fehler",
    "Illogical": "Unlogisch",
    "Too hard": "Zu schwer",
    "Too easy": "Zu leicht",
    "Great": "Toll",
    "{file} is not usable ({error}); playing without a log.": "{file} ist nicht nutzbar ({error}); gespielt wird ohne Protokoll.",
    # decision 316: rolls of the code's own
    "Get past {lock}": "{lock} überwinden",
    "you get into {place}, and the way stays open": "du kommst hinein ({place}), und der Weg bleibt offen",
    "Slip through the dark corridors to {place} after curfew": "Nach der Sperrstunde durch die dunklen Gänge schleichen ({place})",
    "you reach {place} unseen": "du kommst ungesehen an ({place})",
    "out after curfew, caught by {who}": "nach der Sperrstunde unterwegs, erwischt von {who}",
    "{who} catches you: −{points} points for {circle}, back to bed": "{who} erwischt dich: −{points} Punkte für {circle}, zurück ins Bett",
    # decision 327: what the code itself writes into the memory of the game
    "Waited in vain for the character: {what}": "Hat vergeblich gewartet: {what}",
    "summoned: {what}": "vorgeladen: {what}",
    "{circle} won {points} points because of {name}: {reason}": "{circle} hat {points} Punkte gewonnen, wegen {name}: {reason}",
    "{circle} lost {points} points because of {name}: {reason}": "{circle} hat {points} Punkte verloren, wegen {name}: {reason}",
    "{name} has earned a detention.": "{name} muss nachsitzen.",
    "missed detention": "Nachsitzen versäumt",
    "assaulting {names}": "Angriff auf {names}",
}
