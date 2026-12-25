"""German versions of the player-facing strings (decision 307): English as the code writes it -> German.

The engine room's pages (valar/engine_web.py), the titles and descriptions of its items (valar/engine.py) and the
errors it shows.
"""

DE: dict[str, str] = {
    # --- the pages ---
    "Saved. It applies from the next turn.": "Gespeichert. Es gilt ab dem nächsten Zug.",
    "Saved. It applies after a restart.": "Gespeichert. Es gilt nach einem Neustart.",
    "Back to the built-in version.": "Zurück zur eingebauten Fassung.",
    "Note kept for Claude.": "Notiz für Claude gespeichert.",
    "Note marked done.": "Notiz als erledigt markiert.",
    "Note open again.": "Notiz wieder offen.",
    "Note deleted.": "Notiz gelöscht.",
    "Asked ComfyUI to paint it again; reload in half a minute.":
        "ComfyUI malt es neu; lade die Seite in einer halben Minute neu.",
    "Not asked: no address set, it is already waiting, or the prompt it came from is unknown.":
        "Nicht angefragt: Keine Adresse gesetzt, es wartet schon, oder der Prompt, aus dem es stammt, ist unbekannt.",
    "Picture deleted. It is painted anew the next time the character meets them or is there.":
        "Bild gelöscht. Es wird neu gemalt, sobald die Figur die Person wieder trifft oder wieder dort ist.",
    "Built-in.": "Eingebaut.",
    "Your version, in use since the start.": "Deine Fassung, in Gebrauch seit dem Start.",
    "Your version is saved; it applies after a restart.":
        "Deine Fassung ist gespeichert; sie gilt nach einem Neustart.",
    "Back to built-in after a restart; your earlier version is still in use until then.":
        "Nach einem Neustart wieder eingebaut; bis dahin gilt noch deine frühere Fassung.",
    "Your version could not be used at this start, so the built-in one runs. Why:":
        "Deine Fassung war bei diesem Start nicht verwendbar, darum läuft die eingebaute. Grund:",
    "yours": "deine",
    "open notes for Claude": "offene Notizen für Claude",
    "{n} note": "{n} Notiz",
    "{n} notes": "{n} Notizen",
    "Open again": "Wieder öffnen",
    "Done": "Erledigt",
    "Delete": "Löschen",
    "About": "Betrifft",
    "General": "Allgemein",
    "Note for Claude": "Notiz für Claude",
    "What should change, and why: what happened in play, what you want instead.":
        "Was soll sich ändern, und warum: Was ist im Spiel passiert, was willst du stattdessen?",
    "Keep the note": "Notiz speichern",
    "Restart the game server": "Spielserver neu starten",
    "Takes a few seconds; the page answers again after it.":
        "Dauert ein paar Sekunden; danach antwortet die Seite wieder.",
    "Restart the game server to apply a saved data file.":
        "Starte den Spielserver neu, damit eine gespeicherte Datendatei gilt.",
    "This server was started without VALAR_DATEN, so it reads no data files of its own; the server in Docker does.":
        ("Dieser Server wurde ohne VALAR_DATEN gestartet und liest darum keine eigenen Datendateien; der Server in "
         "Docker schon."),
    "Engine room": "Maschinenraum",
    ("Everything the code tells the model, everything it says in its own words, and the numbers and switches it "
     "decides by.\nChange any of it here: your version is kept in the data folder, stays through updates, and "
     "<i>Back to built-in</i> undoes\nit. Or leave a note for Claude on any of it: open notes are what Claude reads "
     "and works on next time."):
        ("Alles, was der Code dem Modell sagt, alles, was er in eigenen Worten sagt, und die Zahlen und Schalter, "
         "nach denen er entscheidet.\nÄndere hier, was du willst: Deine Fassung liegt im Datenordner, übersteht "
         "Updates, und <i>Zurück zur eingebauten</i> macht\nsie rückgängig. Oder hinterlass Claude zu allem eine "
         "Notiz: Offene Notizen liest Claude beim nächsten Mal und arbeitet sie ab."),
    ("Prompts, messages and rules apply from the next turn. The data files apply after a restart. Ask Claude\nto run "
     "the bench after a prompt change: it plays fixed scenes against the model and checks what the world did."):
        ("Prompts, Meldungen und Regeln gelten ab dem nächsten Zug, die Datendateien nach einem Neustart. Bitte "
         "Claude nach einer\nPrompt-Änderung, die Bench laufen zu lassen: Sie spielt feste Szenen gegen das Modell "
         "und prüft, was die Welt getan hat."),
    "Not used at this start:": "Bei diesem Start nicht verwendet:",
    "Prompts": "Prompts",
    "Pictures": "Bilder",
    "Rules": "Regeln",
    "Messages": "Meldungen",
    "Data": "Daten",
    "Notes for Claude ({n})": "Notizen für Claude ({n})",
    "What the model is told.": "Was das Modell gesagt bekommt.",
    ("Portraits, places and scenes painted by your ComfyUI while you\nplay (<a href=\"/werkstatt/regeln#rule.comfy_url\">its "
     "address</a>: {address}).\n<a href=\"/werkstatt/bilder\">The pictures painted so far</a>."):
        ("Porträts, Orte und Szenen, die dein ComfyUI malt, während du\nspielst (<a "
         "href=\"/werkstatt/regeln#rule.comfy_url\">seine Adresse</a>: {address}).\n<a "
         "href=\"/werkstatt/bilder\">Die bisher gemalten Bilder</a>."),
    "not set, so no pictures": "nicht gesetzt, also keine Bilder",
    ("<a href=\"/werkstatt/regeln\">Numbers, switches and word lists</a>\n({count}, {own} yours{notes}): what counts "
     "as an assault,\nhow many points, fines, what the night passes on, what the storyteller sees."):
        ("<a href=\"/werkstatt/regeln\">Zahlen, Schalter und Wortlisten</a>\n({count}, {own} deine{notes}): was als "
         "Übergriff zählt,\nwie viele Punkte, Geldstrafen, was die Nacht weiterträgt, was der Erzähler sieht."),
    ", {n} notes": ", {n} Notizen",
    ", 1 notes": ", 1 Notiz",
    "All {count}\nsentences the code writes itself ({own} yours)":
        "Alle {count}\nSätze, die der Code selbst schreibt ({own} deine)",
    "Data (after a restart)": "Daten (nach einem Neustart)",
    "Notes for Claude": "Notizen für Claude",
    ("Claude reads them from <a href=\"/werkstatt/notizen.md\">notizen.md</a> (also in the data folder, "
     "werkstatt/notes.json).\nMark a note done once it is dealt with."):
        ("Claude liest sie aus <a href=\"/werkstatt/notizen.md\">notizen.md</a> (auch im Datenordner, "
         "werkstatt/notes.json).\nMarkiere eine Notiz als erledigt, sobald sie umgesetzt ist."),
    "Done ({n})": "Erledigt ({n})",
    "The version of {when} is in the editor. Save to use it again.":
        "Die Fassung vom {when} steht im Editor. Speichere, um sie wieder zu verwenden.",
    "Your version, since {since}.": "Deine Fassung, seit {since}.",
    "Load into the editor": "In den Editor laden",
    "Back to built-in": "Zurück zur eingebauten",
    "Decisions: {decisions}. Key: {key}.": "Entscheidungen: {decisions}. Schlüssel: {key}.",
    "Save": "Speichern",
    "The built-in version": "Die eingebaute Fassung",
    "Earlier versions ({n})": "Frühere Fassungen ({n})",
    "For what you cannot or do not want to change yourself: Claude reads it next time and works on it.":
        ("Für alles, was du nicht selbst ändern kannst oder willst: Claude liest es beim nächsten Mal und kümmert "
         "sich darum."),
    "on": "an",
    "off": "aus",
    "English": "Englisch",
    "German": "Deutsch",
    "Built-in: {value}.": "Eingebaut: {value}.",
    " Decision {decisions}.": " Entscheidung {decisions}.",
    ("The numbers, switches and word lists the code decides by. A change applies from the next turn. Logic itself "
     "(when a\nrule fires, what it does) is code: leave a note for Claude at the end."):
        ("Die Zahlen, Schalter und Wortlisten, nach denen der Code entscheidet. Eine Änderung gilt ab dem nächsten "
         "Zug. Die Logik\nselbst (wann eine Regel greift, was sie tut) ist Code: Hinterlass Claude dafür unten eine "
         "Notiz."),
    "Recent changes": "Letzte Änderungen",
    "ComfyUI answers.": "ComfyUI antwortet.",
    "No address set.": "Keine Adresse gesetzt.",
    "Paint again": "Neu malen",
    ("After every turn the game asks your ComfyUI for whoever is there and the place, if they have no picture yet. "
     "It never\nwaits for it: a picture shows from the turn after it is done. The written people and places\ncome with "
     "fixed pictures; <a href=\"/werkstatt/regeln#rule.own_pictures_first\">a switch</a> lets your ComfyUI paint them "
     "too."):
        ("Nach jedem Zug bittet das Spiel dein ComfyUI um ein Bild von allen Anwesenden und vom Ort, wenn sie noch "
         "keines haben.\nEs wartet nie darauf: Ein Bild erscheint ab dem Zug, nachdem es fertig ist. Die festen Figuren "
         "und Orte\nbringen ihre Bilder mit; <a href=\"/werkstatt/regeln#rule.own_pictures_first\">ein Schalter</a> lässt "
         "dein ComfyUI auch sie malen."),
    "In play the fixed picture is shown.": "Im Spiel ist das feste Bild zu sehen.",
    "Waiting: {waiting}. Painted since the start: {painted}.":
        "Wartend: {waiting}. Seit dem Start gemalt: {painted}.",
    "Last problem: {problem}": "Letztes Problem: {problem}",
    "People ({n})": "Leute ({n})",
    "Places ({n})": "Orte ({n})",
    "Scenes ({n})": "Szenen ({n})",
    "A whole number, please.": "Bitte eine ganze Zahl.",
    "A single name.": "Ein einzelner Name.",
    "English or German.": "Englisch oder Deutsch.",
    "An address like http://192.168.1.179:8188, or empty.": "Eine Adresse wie http://192.168.1.179:8188, oder leer.",
    "Empty. To use the built-in text, choose Back to built-in.":
        "Leer. Für den eingebauten Text wähle „Zurück zur eingebauten“.",
    "A brace that is not a placeholder: write {{ and }} for a brace of its own.":
        "Eine geschweifte Klammer, die kein Platzhalter ist: Schreib {{ und }} für eine eigene Klammer.",
    # --- the items of the room: titles, descriptions, groups (valar/engine.py) ---
    "The storyteller": "Der Erzähler",
    ("The system prompt of every turn: who the model is, how it tells, how the world answers, when it asks for a "
     "roll. {world} is filled with the world text and {language} with the game's language."):
        ("Der Systemprompt jedes Zuges: wer das Modell ist, wie es erzählt, wie die Welt antwortet, wann es einen "
         "Wurf verlangt. {world} wird mit dem Welttext gefüllt, {language} mit der Sprache des Spiels."),
    "252 and every decision since that changed it, recently 294, 295, 299":
        "252 und jede spätere Entscheidung, die ihn geändert hat, zuletzt 294, 295, 299",
    "The world in a few lines": "Die Welt in wenigen Zeilen",
    "What the storyteller knows of the world before anything else; it goes where the storyteller prompt says {world}.":
        "Was der Erzähler vor allem anderen von der Welt weiß; es steht dort, wo der Erzähler-Prompt {world} sagt.",
    "The change forms": "Die Änderungsformen",
    ("The list in every turn's task of the changes the model may ask for, one form per line. Reword them freely; a "
     "new type or field needs code (leave a note for Claude). A form whose type the code does not know is ignored."):
        ("Die Liste der Änderungen, die das Modell verlangen darf, in der Aufgabe jedes Zuges, eine Form pro Zeile. "
         "Formuliere sie frei um; ein neuer Typ oder ein neues Feld braucht Code (hinterlass Claude eine Notiz). "
         "Eine Form, deren Typ der Code nicht kennt, wird übergangen."),
    "252 and the decisions of each change": "252 und die Entscheidungen zu jeder Änderung",
    "The roll form": "Die Wurfform",
    "How the model asks for a roll, in every turn's task. Reword freely; new fields need code.":
        ("Wie das Modell einen Wurf verlangt, in der Aufgabe jedes Zuges. Frei umformulierbar; neue Felder brauchen "
         "Code."),
    "Telling a roll's outcome": "Den Ausgang eines Wurfs erzählen",
    "The instruction in the task after the die has spoken, before the code's result.":
        "Die Anweisung in der Aufgabe, nachdem der Würfel gesprochen hat, vor dem Ergebnis des Codes.",
    "The opening": "Der Einstieg",
    "The instruction for the first scene of a new game, after the code has named where it plays.":
        "Die Anweisung für die erste Szene eines neuen Spiels, nachdem der Code genannt hat, wo sie spielt.",
    "The night": "Die Nacht",
    ("The system prompt of the night: what the world does while the character sleeps (word that travels, what people "
     "decide, who is summoned)."):
        ("Der Systemprompt der Nacht: was die Welt tut, während die Figur schläft (Gerede, das sich herumspricht, "
         "was Leute beschließen, wer vorgeladen wird)."),
    "The character's own story": "Die eigene Geschichte der Figur",
    "The system prompt that writes one hidden questline for the character from their sheet and background.":
        ("Der Systemprompt, der aus Bogen und Hintergrund der Figur einen verborgenen Handlungsstrang für sie "
         "schreibt."),
    "The long memory": "Das lange Gedächtnis",
    "The system prompt that retells the story so far once the older days no longer fit into a turn, and says which lasting facts still hold.":
        "Der System-Prompt, der die bisherige Geschichte neu erzählt, sobald die älteren Tage nicht mehr in einen Zug passen, und sagt, welche bleibenden Fakten noch gelten.",
    "The diary": "Das Tagebuch",
    "The system prompt that sums up a finished day for the memory of later turns.":
        "Der Systemprompt, der einen abgeschlossenen Tag für das Gedächtnis späterer Züge zusammenfasst.",
    "A portrait": "Ein Porträt",
    ("The text ComfyUI paints a person from: {name}, {role} (what they are, e.g. teacher, student) and {description} "
     "(as the game knows them) are filled in. Already painted portraits stay; Paint again on the pictures page "
     "paints one from this text as it is now."):
        ("Der Text, nach dem ComfyUI eine Person malt: {name}, {role} (was sie ist, etwa Lehrer, Student) und "
         "{description} (wie das Spiel sie kennt) werden eingesetzt. Schon gemalte Porträts bleiben; „Neu malen“ auf "
         "der Bilderseite malt eines nach diesem Text, wie er jetzt ist."),
    "A place": "Ein Ort",
    "The text ComfyUI paints a place from: {name}, {within} (the larger place it belongs to) and {description}.":
        ("Der Text, nach dem ComfyUI einen Ort malt: {name}, {within} (der größere Ort, zu dem er gehört) und "
         "{description}."),
    "A scene": "Eine Szene",
    ("The text ComfyUI paints a moment from, when you choose Paint this scene under a turn: {place}, {description} (of "
     "the place), {light} (by the hour), {people} (up to three who are named in it, with their looks), {character} "
     "(yours) and {moment} (the narration without the spoken words)."):
        ("Der Text, nach dem ComfyUI einen Moment malt, wenn du unter einem Zug „Szene malen“ wählst: {place}, "
         "{description} (des Orts), {light} (nach der Uhrzeit), {people} (bis zu drei, die darin genannt sind, mit ihrem "
         "Aussehen), {character} (deine Figur) und {moment} (die Erzählung ohne die gesprochenen Worte)."),
    "The ComfyUI workflow": "Der ComfyUI-Workflow",
    ("ComfyUI's API format (in ComfyUI: Workflow, Export (API)), pasted whole. Placeholders: \"{prompt}\" in the "
     "text node, and \"{seed}\", \"{width}\", \"{height}\", \"{out_width}\", \"{out_height}\" as whole values. The "
     "first picture it saves is kept; a WebP keeps the data folder small."):
        ("Das API-Format von ComfyUI (in ComfyUI: Workflow, Export (API)), ganz eingefügt. Platzhalter: \"{prompt}\" "
         "im Textknoten und \"{seed}\", \"{width}\", \"{height}\", \"{out_width}\", \"{out_height}\" als ganze "
         "Werte. Das erste Bild, das er speichert, wird behalten; WebP hält den Datenordner klein."),
    ("A sentence the code writes itself, to the player or to the model. Words in braces are filled by the code and "
     "must stay as they are."):
        ("Ein Satz, den der Code selbst schreibt, an den Spieler oder an das Modell. Wörter in geschweiften Klammern "
         "füllt der Code; sie müssen bleiben, wie sie sind."),
    "Announce": "Ankündigung",
    "Announce end": "Ende der Ankündigung",
    "As told": "Wie erzählt",
    "Chronicle talk": "Gerede in der Chronik",
    "Failed gives": "Gescheitertes Geben",
    "Found needs win": "Wiederfinden nur als Gewinn",
    "Found not won": "Fund nicht gewonnen",
    "Gone needs failure": "Verschwinden nur als Preis",
    "More": "Weitere",
    "No appointment day": "Kein Tag für die Verabredung",
    "No appointment place": "Kein Ort für die Verabredung",
    "No circle": "Kein Zirkel",
    "No day sleep": "Kein Schlaf am Tag",
    "No formula": "Keine Formel",
    "No place": "Kein Ort",
    "No skill": "Keine Fertigkeit",
    "Not happened": "Nicht geschehen",
    "Not here": "Nicht hier",
    "Not here gives": "Nicht hier, gibt nichts",
    "Not in pack": "Nicht im Gepäck",
    "Roll first": "Erst würfeln",
    "Too much": "Zu viel",
    "Trimmed gift": "Gekürzte Gabe",
    "Unknown change": "Unbekannte Änderung",
    "Wait busy": "Warten: hier ist etwas los",
    "Wait overnight": "Warten über Nacht",
    "Wait past": "Warten: Zeit vorbei",
    "The rules data: attributes, skills, difficulties, the coins, magic and formulas.":
        "Die Regeldaten: Attribute, Fertigkeiten, Schwierigkeiten, die Münzen, Magie und Formeln.",
    ("The world's data: places, ways, people, the timetable, Circles, threads, start kits. Add and reword freely; "
     "renaming or removing a place or person the running game uses can break it."):
        ("Die Daten der Welt: Orte, Wege, Leute, der Stundenplan, Zirkel, Fäden, Startausrüstungen. Ergänze und "
         "formuliere frei um; einen Ort oder eine Person, die das laufende Spiel nutzt, umzubenennen oder zu "
         "entfernen, kann es beschädigen."),
    "The game": "Das Spiel",
    "Hands and violence": "Hände und Gewalt",
    "Points and standing": "Punkte und Ansehen",
    "The law and money": "Gesetz und Geld",
    "What the storyteller sees": "Was der Erzähler sieht",
    "A turn": "Ein Zug",
    "The game's language": "Die Sprache des Spiels",
    ("English or German: the storyteller narrates in it, and the game's messages and pages follow. Names of places "
     "and people stay as they are. Takes effect after a restart (Restart the game server, above)."):
        ("Englisch oder Deutsch: Der Erzähler erzählt darin, Meldungen und Seiten des Spiels folgen. Namen von Orten "
         "und Leuten bleiben, wie sie sind. Wirkt nach einem Neustart (Spielserver neu starten, oben)."),
    "ComfyUI's address": "Adresse von ComfyUI",
    ("Where the game asks for pictures, e.g. http://192.168.1.179:8188 (the PC in the home network; the Synology "
     "does not reach Tailscale addresses). Empty: no pictures."):
        ("Wo das Spiel Bilder anfragt, z. B. http://192.168.1.179:8188 (der PC im Heimnetz; die Synology erreicht "
         "keine Tailscale-Adressen). Leer: keine Bilder."),
    "Your ComfyUI's pictures first": "Bilder deines ComfyUI zuerst",
    ("The written people and places come with fixed pictures. On: your ComfyUI paints them too, and its picture is shown "
     "instead as soon as there is one. Off: ComfyUI paints only who and what the game invented."):
        ("Die festen Figuren und Orte bringen Bilder mit. An: Dein ComfyUI malt sie auch, und sein Bild wird gezeigt, "
         "sobald es da ist. Aus: ComfyUI malt nur, was das Spiel erfunden hat."),
    "Moving places": "Bewegte Orte",
    ("A few places move silently when the character arrives. A device set to less motion shows the still picture anyway."):
        ("Einige Orte bewegen sich lautlos, wenn die Figur ankommt. Ein Gerät mit der Einstellung „Bewegung reduzieren“ "
         "zeigt trotzdem das Standbild."),
    "Portrait size (pixels)": "Porträtgröße (Pixel)",
    "The side of a portrait as kept.": "Die Seitenlänge eines Porträts, wie es gespeichert wird.",
    "Place picture width (pixels)": "Breite eines Ortsbilds (Pixel)",
    "A hand on someone is rolled on the body": "Hand an jemanden: Wurf auf den Körper",
    "A roll the model opens on a word skill for an act of the hands is moved to the body skill.":
        ("Einen Wurf, den das Modell für eine Tat der Hände auf eine Wortfertigkeit öffnet, verschiebt der Code auf "
         "die Körperfertigkeit."),
    "Success at a wrong act wins no favour": "Erfolg bei einer Untat bringt keine Gunst",
    ("Whoever the character lays hands on never thinks better of them for it, thinks worse once it is settled, and "
     "tells no secret for it."):
        ("Wer von der Figur angefasst wird, denkt deshalb nie besser von ihr, nach der Sache schlechter, und verrät "
         "dafür kein Geheimnis."),
    "Those in charge answer an assault": "Wer Aufsicht hat, ahndet einen Übergriff",
    ("A teacher or prefect present takes Circle points for an assault when nobody else did, and nobody gives points "
     "in that reply."):
        ("Ein anwesender Lehrer oder Präfekt zieht für einen Übergriff Zirkelpunkte ab, wenn es sonst niemand getan "
         "hat, und in dieser Antwort vergibt niemand Punkte."),
    "Points taken for an assault": "Punktabzug für einen Übergriff",
    "How many Circle points the backstop takes.": "Wie viele Zirkelpunkte die Absicherung abzieht.",
    "Words for a blow": "Wörter für einen Schlag",
    "Words that make an act an assault whatever the die says. List every form (slap, slaps, slapped).":
        ("Wörter, die eine Tat zum Übergriff machen, egal was der Würfel sagt. Nenne jede Form (Ohrfeige, ohrfeigt, "
         "geohrfeigt)."),
    "Phrases that only look like blows": "Wendungen, die nur wie Schläge aussehen",
    "Never an assault (hit on, strike up).": "Nie ein Übergriff (vorschlagen, einen Weg einschlagen).",
    "Words for a touch": "Wörter für eine Berührung",
    "A touch is wrong only when it was rolled against the person or lands on an intimate place.":
        ("Eine Berührung ist nur dann ein Übergriff, wenn gegen die Person gewürfelt wurde oder sie eine intime "
         "Stelle trifft."),
    "Intimate places": "Intime Stellen",
    "A touch here is an assault without a roll.": "Eine Berührung hier ist ohne Wurf ein Übergriff.",
    "The body skill": "Die Körperfertigkeit",
    "The skill an act of the hands is moved to.": "Die Fertigkeit, auf die eine Tat der Hände verschoben wird.",
    "Word skills": "Wortfertigkeiten",
    "Skills for words meant to change a mind; never for hands.":
        "Fertigkeiten für Worte, die jemanden umstimmen sollen; nie für Hände.",
    "Skills that can win a secret": "Fertigkeiten, die ein Geheimnis entlocken können",
    "A success on one of these against someone may make them tell a secret.":
        "Ein Erfolg mit einer davon gegen jemanden kann ihn ein Geheimnis verraten lassen.",
    "Most points at once": "Höchstens so viele Punkte auf einmal",
    "The most a teacher or prefect gives or takes in one go.":
        "Das Meiste, was ein Lehrer oder Präfekt auf einmal gibt oder abzieht.",
    "Points that get talked about": "Punkte, über die geredet wird",
    "A gain or loss of this many points at once is talked about in the school.":
        "Ein Gewinn oder Verlust von so vielen Punkten auf einmal spricht sich in der Schule herum.",
    "Talk alone lifts an attitude while it is at most": "Reden allein hebt eine Haltung, solange sie höchstens ist",
    "Without a success or a gift, talk makes someone think better of the character only up to here (-2 to 2).":
        ("Ohne Erfolg oder Geschenk bringt Reden jemanden nur bis hierhin dazu, besser von der Figur zu denken (-2 "
         "bis 2)."),
    "Highest fine (Pfennig)": "Höchste Geldstrafe (Pfennig)",
    "200 is two Gulden.": "200 sind zwei Gulden.",
    "Longest time in the stocks (hours)": "Längste Zeit am Pranger (Stunden)",
    "Longest time in the cell (hours)": "Längste Zeit in der Zelle (Stunden)",
    "Cell hours for each Groschen not paid": "Zellenstunden je nicht bezahltem Groschen",
    "A loan is due within (days)": "Ein Darlehen ist fällig binnen (Tagen)",
    "At most this many times what was lent is owed": "Höchstens das so Vielfache des Geliehenen ist geschuldet",
    "Word passed on per night": "Weitergetragenes Gerede pro Nacht",
    "People who change their mind per night": "Leute, die pro Nacht ihre Meinung ändern",
    "Summons per night": "Vorladungen pro Nacht",
    "Witnesses that make a deed school news": "Zeugen, die eine Tat zum Schulgespräch machen",
    "A deed this many saw may reach the whole school in one night.":
        "Eine Tat, die so viele gesehen haben, kann in einer Nacht die ganze Schule erreichen.",
    "Notes of the story shown each turn": "Notizen der Geschichte, die jeder Zug zeigt",
    "What a person has heard of the character": "Was eine Person über die Figur gehört hat",
    "Lines per person, newest.": "Zeilen pro Person, die neuesten.",
    "What a person saw the character do": "Was eine Person die Figur tun sah",
    "Deeds per person.": "Taten pro Person.",
    "Lines of what passed between the character and a person":
        "Zeilen dazu, was zwischen der Figur und einer Person geschah",
    "Apart this long, the storyteller tells how a person moved on (minutes)":
        "Nach so langer Trennung erzählt der Erzähler, wie es einer Person inzwischen ergangen ist (Minuten)",
    "A crowd is more people than": "Eine Menge sind mehr Leute als",
    "In a crowd a thread's person counts only when named.":
        "In einer Menge zählt die Person eines Fadens nur, wenn sie genannt wird.",
    "Far places named in the state": "Ferne Orte, die der Stand nennt",
    "Tokens of earlier days in a prompt": "Tokens früherer Tage in einem Prompt",
    "Tokens of lasting facts in a prompt": "Tokens bleibender Fakten in einem Prompt",
    "Clues on a hidden thread before its truth is in reach":
        "Hinweise auf einen verborgenen Faden, bevor seine Wahrheit in Reichweite ist",
    "Changes with consequences per turn": "Änderungen mit Folgen pro Zug",
    "More are corrections.": "Weitere werden zu Korrekturen.",
    "Lines of lore kept per turn": "Zeilen Weltwissen, die pro Zug behalten werden",
    "Corrections shown per turn": "Angezeigte Korrekturen pro Zug",
    "How long someone waits at an appointment (minutes)": "Wie lange jemand bei einer Verabredung wartet (Minuten)",
    "A lesson or meal the player names is waited for up to (minutes)":
        "Auf eine Stunde oder Mahlzeit, die der Spieler nennt, wird gewartet bis zu (Minuten)",
    "A roll that needed at most this teaches nothing": "Ein Wurf, der höchstens so viel brauchte, lehrt nichts",
    "Against grinding.": "Gegen stumpfes Wiederholen.",
    "Passive checks: this plus the bonus": "Passive Proben: dies plus der Bonus",
    "Skill points per level": "Fertigkeitspunkte pro Stufe",
}
