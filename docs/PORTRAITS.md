# Portraits

Pictures of the cast beside their spoken lines (decision 271). Since decision 345 they are photographs, made once with
Higgsfield and shipped with the game; the oil paintings before them are in the git history. People the game invents are
painted by the author's ComfyUI in the same look (decision 302).

## How to make and add one

1. Generate at **1024 × 1024** (square). The prompts below are plain English sentences for current image models
   (Krea, MiniMax H3 image and similar); each ends with the same style sentence, so the set stays consistent. Keep one
   seed and sampler for the whole set; make three or four per person and keep the best.
2. Scale down to **512 × 512** and save as **WebP** (quality about 80, 10 to 25 KB each). PNG or JPG work too.
3. Name the file after the person's id and put it into `valar/static/bilder/`, for example
   `valar/static/bilder/achterberg.webp`.

The page shows a picture as soon as the file is there (no restart). A paragraph with a spoken line gets the picture of
the person named nearest to the quote. People without a file show no picture. On the NAS the pictures arrive with the
next merge, since they are part of the image.

Style sentence (already in every prompt):

```text
Photographic head-and-shoulders portrait, square format, face centred in the upper two thirds, looking slightly toward the camera. A real photograph like a frame from a quiet historical film: muted colours, true-to-life skin, hair, wool and leather, 50 mm lens, shallow depth of field, fine film grain, soft window light from the left, plain dark warm-grey backdrop. Nothing modern. No text, no frame, no border.
```

## The cast (22)

### Rector Mechthild Raabe — `raabe`

Rector, no Circle

```text
A tall woman of sixty, Rector of a castle school for mages. Long iron-grey hair in two heavy braids over her shoulders, a lined angular face, calm grey eyes, a thin mouth that rarely smiles. High-collared charcoal academic gown, a fine silver chain disappearing under the collar. One hand raised near her chin shows a pale branching scar of storm-burn across the back, like frozen lightning. Expression: patient, unreadable, authority without effort. Photographic head-and-shoulders portrait, square format, face centred in the upper two thirds, looking slightly toward the camera. A real photograph like a frame from a quiet historical film: muted colours, true-to-life skin, hair, wool and leather, 50 mm lens, shallow depth of field, fine film grain, soft window light from the left, plain dark warm-grey backdrop. Nothing modern. No text, no frame, no border.
```

### Magister Ruprecht Kaltenbach — `kaltenbach`

Formulae, head of Ironwind (iron grey and white)

```text
A broad-shouldered man in his late forties with a full bushy red beard and short red hair greying at the temples, ruddy cheeks, loud laughing eyes. Fitted iron-grey duelling coat with white piping, high collar and brass buttons, a white sash across the chest. Expression: a big booming grin, mid-laugh, a drill master who enjoys his work. Photographic head-and-shoulders portrait, square format, face centred in the upper two thirds, looking slightly toward the camera. A real photograph like a frame from a quiet historical film: muted colours, true-to-life skin, hair, wool and leather, 50 mm lens, shallow depth of field, fine film grain, soft window light from the left, plain dark warm-grey backdrop. Nothing modern. No text, no frame, no border.
```

### Magistra Leonore Funck — `funck`

Ember Arts, head of Emberhold (red and gold)

```text
An elegant woman of about fifty with dark hair pinned up severely, sharp cheekbones, arched eyebrows and a knowing, slightly mocking half-smile. Long deep-red coat with gold embroidery at collar and cuffs. Close-fitting black leather gloves with a slim gold ring over every finger; one gloved hand rests at her collar. Expression: amused, measuring, sharp-tongued. Photographic head-and-shoulders portrait, square format, face centred in the upper two thirds, looking slightly toward the camera. A real photograph like a frame from a quiet historical film: muted colours, true-to-life skin, hair, wool and leather, 50 mm lens, shallow depth of field, fine film grain, soft window light from the left, plain dark warm-grey backdrop. Nothing modern. No text, no frame, no border.
```

### Brother Anselm Hartig — `hartig`

Wardcraft, head of Wardstone (slate blue)

```text
A lean man in his fifties with a close-shaven head, a short grey beard, deep-set watchful pale-blue eyes and a weathered face. Plain grey monk's habit, hood down around his shoulders, a slate-blue cord at the neck and a simple iron storm-sigil pendant. Expression: quiet and gentle, yet clearly noticing everything; a faint wariness. Photographic head-and-shoulders portrait, square format, face centred in the upper two thirds, looking slightly toward the camera. A real photograph like a frame from a quiet historical film: muted colours, true-to-life skin, hair, wool and leather, 50 mm lens, shallow depth of field, fine film grain, soft window light from the left, plain dark warm-grey backdrop. Nothing modern. No text, no frame, no border.
```

### Mother Wiebke Holm — `holm`

Lifeflow, Healing, Brewing, head of Wellspring (green and bronze)

```text
A small round woman in her late fifties with rosy cheeks, crinkled laughing eyes and curly brown-grey hair escaping a green headscarf. A green apron with bronze trim over a plain dress, sleeves rolled to the elbows, a sprig of dried herbs tucked behind one ear, herb stains on her forearms. Expression: warm, mid-laugh, busy and kind. Photographic head-and-shoulders portrait, square format, face centred in the upper two thirds, looking slightly toward the camera. A real photograph like a frame from a quiet historical film: muted colours, true-to-life skin, hair, wool and leather, 50 mm lens, shallow depth of field, fine film grain, soft window light from the left, plain dark warm-grey backdrop. Nothing modern. No text, no frame, no border.
```

### Magister Konstantin Weil — `weil`

Storm Lore and Crystal Lore, head of Farsight (violet and silver)

```text
A thin pale man in his forties with a narrow face, hollow cheeks and lank dark hair tucked behind his ears. Small round spectacles with faintly violet crystal lenses that catch the light. Long dark-violet coat with silver thread at the cuffs; ink-stained fingertips raised near his lips as if about to share a secret. Expression: intent, secretive, a slightly feverish curiosity. Photographic head-and-shoulders portrait, square format, face centred in the upper two thirds, looking slightly toward the camera. A real photograph like a frame from a quiet historical film: muted colours, true-to-life skin, hair, wool and leather, 50 mm lens, shallow depth of field, fine film grain, soft window light from the left, plain dark warm-grey backdrop. Nothing modern. No text, no frame, no border.
```

### Jost Moorbeck — `moorbeck`

grounds warden, Beast Lore

```text
A huge heavy man in his fifties with a broad weathered face, small patient eyes and a thick brown beard singed short and curled on one side from an old burn. A battered, glistening dark oilskin coat, a wide-brimmed oilskin hat pushed back. Beside his shoulder the head of a large shaggy grey hound with faint blue sparks in its fur. Expression: slow, calm, protective. Photographic head-and-shoulders portrait, square format, face centred in the upper two thirds, looking slightly toward the camera. A real photograph like a frame from a quiet historical film: muted colours, true-to-life skin, hair, wool and leather, 50 mm lens, shallow depth of field, fine film grain, soft window light from the left, plain dark warm-grey backdrop. Nothing modern. No text, no frame, no border.
```

### Ottilie Grimm — `grimm`

caretaker

```text
A bony old woman in her seventies with a thin pinched face, a hooked nose, sharp suspicious dark eyes and grey hair scraped into a tight bun. A shapeless black dress, a heavy ring of iron keys at her belt. She holds a small brass lantern up near her face, its warm light falling on her from below. Expression: suspicious, as if she has just caught you out after curfew. Photographic head-and-shoulders portrait, square format, face centred in the upper two thirds, looking slightly toward the camera. A real photograph like a frame from a quiet historical film: muted colours, true-to-life skin, hair, wool and leather, 50 mm lens, shallow depth of field, fine film grain, soft window light from the left, plain dark warm-grey backdrop. Nothing modern. No text, no frame, no border.
```

### Henrike Vossberg — `vossberg`

Wardstone prefect, 17

```text
A tall twenty-one-year-old woman with a long freckled face, strawberry-blond hair in a neat practical braid and earnest pale eyes. Dark school robes with a slate-blue scarf, a silver prefect's badge polished to a shine on her chest; she holds a small notebook and pencil at the ready. Expression: dutiful, a little self-important, trying to look older. Photographic head-and-shoulders portrait, square format, face centred in the upper two thirds, looking slightly toward the camera. A real photograph like a frame from a quiet historical film: muted colours, true-to-life skin, hair, wool and leather, 50 mm lens, shallow depth of field, fine film grain, soft window light from the left, plain dark warm-grey backdrop. Nothing modern. No text, no frame, no border.
```

### Konrad Asmus — `asmus`

Ironwind prefect, 17, duelling captain

```text
A broad sturdy twenty-one-year-old man with close-cropped dark-blond hair, a strong jaw and a crooked nose, clearly broken once in a duel. Dark school robes with an iron-grey and white scarf, a prefect's badge, the collar of a padded duelling jacket underneath. Expression: stern parade-ground captain, chin up, but tired eyes. Photographic head-and-shoulders portrait, square format, face centred in the upper two thirds, looking slightly toward the camera. A real photograph like a frame from a quiet historical film: muted colours, true-to-life skin, hair, wool and leather, 50 mm lens, shallow depth of field, fine film grain, soft window light from the left, plain dark warm-grey backdrop. Nothing modern. No text, no frame, no border.
```

### Grete Sommerfeld — `sommerfeld`

Emberhold prefect, 16

```text
A neat composed twenty-year-old woman with sleek dark-brown hair in a perfect low bun and sharp assessing hazel eyes. Dark school robes with a red and gold scarf, a prefect's badge, thin black gloves. Expression: a polite little smile that does not reach her eyes; she is counting what you owe her. Photographic head-and-shoulders portrait, square format, face centred in the upper two thirds, looking slightly toward the camera. A real photograph like a frame from a quiet historical film: muted colours, true-to-life skin, hair, wool and leather, 50 mm lens, shallow depth of field, fine film grain, soft window light from the left, plain dark warm-grey backdrop. Nothing modern. No text, no frame, no border.
```

### Tilo Kehr — `kehr`

Wellspring prefect, 17

```text
A lanky twenty-one-year-old man with a long gentle face, untidy light-brown hair falling into his eyes. Dark school robes with a green and bronze scarf, a prefect's badge, shirt cuffs stained green from herbs, the strap of a small linen satchel over one shoulder. Expression: quiet, kind, a little worried. Photographic head-and-shoulders portrait, square format, face centred in the upper two thirds, looking slightly toward the camera. A real photograph like a frame from a quiet historical film: muted colours, true-to-life skin, hair, wool and leather, 50 mm lens, shallow depth of field, fine film grain, soft window light from the left, plain dark warm-grey backdrop. Nothing modern. No text, no frame, no border.
```

### Ilse Marquardt — `marquardt`

Farsight prefect, 17

```text
A pale composed twenty-one-year-old woman with straight ash-blond hair cut at the jaw and a calm serious face. Round spectacles of pale violet crystal glass; around one eye a faint fine tracery of old storm-burn scarring. Dark school robes with a violet and silver scarf and a prefect's badge. Expression: still, reserved, looking slightly past the viewer. Photographic head-and-shoulders portrait, square format, face centred in the upper two thirds, looking slightly toward the camera. A real photograph like a frame from a quiet historical film: muted colours, true-to-life skin, hair, wool and leather, 50 mm lens, shallow depth of field, fine film grain, soft window light from the left, plain dark warm-grey backdrop. Nothing modern. No text, no frame, no border.
```

### Lene Achterberg — `achterberg`

first-year, Wellspring

```text
A sturdy nineteen-year-old farm woman with a broad face, sunburned cheeks and nose, thick straw-blond hair in a rough braid and a defiant level stare. A patched brown wool coat over plain school robes, a green and bronze scarf knotted carelessly. Expression: chin up, daring anyone to say something. Photographic head-and-shoulders portrait, square format, face centred in the upper two thirds, looking slightly toward the camera. A real photograph like a frame from a quiet historical film: muted colours, true-to-life skin, hair, wool and leather, 50 mm lens, shallow depth of field, fine film grain, soft window light from the left, plain dark warm-grey backdrop. Nothing modern. No text, no frame, no border.
```

### Casimir von Dornhagen — `dornhagen`

first-year, Ironwind

```text
A pale slender nineteen-year-old man of noble birth with fine features, perfectly combed silver-blond hair and cool grey eyes with faint shadows under them. Beautifully tailored dark school robes of expensive cloth, an iron-grey and white silk scarf, a signet ring, a thin chain disappearing under his shirt collar. Expression: bored, superior, faintly tired. Photographic head-and-shoulders portrait, square format, face centred in the upper two thirds, looking slightly toward the camera. A real photograph like a frame from a quiet historical film: muted colours, true-to-life skin, hair, wool and leather, 50 mm lens, shallow depth of field, fine film grain, soft window light from the left, plain dark warm-grey backdrop. Nothing modern. No text, no frame, no border.
```

### Ida Kessler — `kessler`

first-year, Farsight

```text
A small quick nineteen-year-old woman with a sharp narrow face, dark hair in two tight braids and bright calculating brown eyes. Plain school robes with a violet and silver scarf, ink stains on her fingertips; she holds a small pale-blue storm crystal up between thumb and finger, appraising it. Expression: shrewd, pricing everything she sees. Photographic head-and-shoulders portrait, square format, face centred in the upper two thirds, looking slightly toward the camera. A real photograph like a frame from a quiet historical film: muted colours, true-to-life skin, hair, wool and leather, 50 mm lens, shallow depth of field, fine film grain, soft window light from the left, plain dark warm-grey backdrop. Nothing modern. No text, no frame, no border.
```

### Matthis Brandt — `brandt`

first-year, Wardstone

```text
A serious thin nineteen-year-old man with a narrow pale face, neatly parted brown hair and anxious grey eyes. A church-grey high-buttoned coat over school robes, a slate-blue scarf, a small wooden storm-sigil on a cord. Cheeks slightly flushed, as if someone just noticed him. Expression: earnest, shy, eager to be good. Photographic head-and-shoulders portrait, square format, face centred in the upper two thirds, looking slightly toward the camera. A real photograph like a frame from a quiet historical film: muted colours, true-to-life skin, hair, wool and leather, 50 mm lens, shallow depth of field, fine film grain, soft window light from the left, plain dark warm-grey backdrop. Nothing modern. No text, no frame, no border.
```

### Fenna Lorch — `lorch`

first-year, Emberhold

```text
A lively nineteen-year-old woman with bouncing auburn curls, freckles and a wide charming smile. A coat slightly too fine for a student, burgundy wool with gold buttons, a little worn at the cuffs, over school robes, a red and gold scarf. Expression: laughing, warm, instantly friendly, with something careful behind the eyes. Photographic head-and-shoulders portrait, square format, face centred in the upper two thirds, looking slightly toward the camera. A real photograph like a frame from a quiet historical film: muted colours, true-to-life skin, hair, wool and leather, 50 mm lens, shallow depth of field, fine film grain, soft window light from the left, plain dark warm-grey backdrop. Nothing modern. No text, no frame, no border.
```

### Jorin Hagedorn — `hagedorn`

first-year, Farsight

```text
A quiet nineteen-year-old man with a thin pale face, dark shadowed eyes and unruly black hair that stands up slightly as if full of static, faint blue sparks at its tips. A too-large dark wool cloak pulled tight around his shoulders over school robes, a violet and silver scarf wound high. Expression: withdrawn, listening to something far away. Photographic head-and-shoulders portrait, square format, face centred in the upper two thirds, looking slightly toward the camera. A real photograph like a frame from a quiet historical film: muted colours, true-to-life skin, hair, wool and leather, 50 mm lens, shallow depth of field, fine film grain, soft window light from the left, plain dark warm-grey backdrop. Nothing modern. No text, no frame, no border.
```

### Wendel Pfaff — `pfaff`

first-year, Wardstone

```text
A round cheerful nineteen-year-old man with full rosy cheeks, curly light-brown hair and kind blue eyes. School robes with a slate-blue scarf, a dusting of flour still in the seams of his coat; he holds out a small round tin of biscuits. Expression: a big, open, friendly smile. Photographic head-and-shoulders portrait, square format, face centred in the upper two thirds, looking slightly toward the camera. A real photograph like a frame from a quiet historical film: muted colours, true-to-life skin, hair, wool and leather, 50 mm lens, shallow depth of field, fine film grain, soft window light from the left, plain dark warm-grey backdrop. Nothing modern. No text, no frame, no border.
```

### Rosamund Eck — `eck`

first-year, Ironwind

```text
A wiry nineteen-year-old woman with very short cropped dark hair, a lean face, a small healing split on her lower lip and bright fierce green eyes. School robes worn loose with the sleeves pushed up, an iron-grey and white scarf, a fencer's leather glove on one hand. Expression: a crooked challenging grin, ready for trouble. Photographic head-and-shoulders portrait, square format, face centred in the upper two thirds, looking slightly toward the camera. A real photograph like a frame from a quiet historical film: muted colours, true-to-life skin, hair, wool and leather, 50 mm lens, shallow depth of field, fine film grain, soft window light from the left, plain dark warm-grey backdrop. Nothing modern. No text, no frame, no border.
```

### Rieke Harms — `harms`

Keeper of the Drowned Bell in Kesselhaven

```text
A broad woman past fifty, keeper of a harbour inn, with a boatman's strong forearms, a thick grey plait over one shoulder, a weathered face and dry, watchful eyes. Coarse brown wool bodice over a linen shirt with rolled sleeves. Expression: unhurried, one eyebrow slightly raised, missing nothing. Photographic head-and-shoulders portrait, square format, face centred in the upper two thirds, looking slightly toward the camera. A real photograph like a frame from a quiet historical film: muted colours, true-to-life skin, hair, wool and leather, 50 mm lens, shallow depth of field, fine film grain, soft window light from the left, plain dark warm-grey backdrop. Nothing modern. No text, no frame, no border.
```
