"""What people think of the character (decision 401): a word for each, as a badge on the People page and as an overview on the
character's own. The numbers behind it stay the code's; five marks show how warm or cold somebody is."""

import html
from collections import Counter
from collections.abc import Callable, Iterable

from valar import bonds, cli, queries, rules
from valar.ui import u

e = html.escape
MOST = 12  # people told one by one on the character's page; the rest stands under People


def word(npc: queries.NpcView, spoken: set[str]) -> str:
    named = set(npc.name.casefold().split())  # "Magister Konstantin Weil" also speaks as "Weil"
    met = bool(npc.memories or npc.tie or npc.follows) or any(set(name.split()) <= named for name in spoken)
    return bonds.word(npc.attitude, npc.tie, met=met)


def badge(told: str) -> str:
    return f'<span class="band" data-band="{bonds.KIND.get(told, "neutral")}">{e(u(told))}</span>'


def marks(attitude: int) -> str:
    """Five marks from cold to warm, the one that counts lit."""
    dots = "".join(f'<circle cx="{5 + 11 * n}" cy="5" r="{4 if n == attitude + 2 else 2.5}"{" class=\"an\"" if n == attitude + 2 else ""}/>' for n in range(5))
    return f'<svg class="waerme" data-waerme="{attitude + 2}" viewBox="0 0 54 10" role="img" aria-label="{e(u(FELT[attitude]))}">{dots}</svg>'


FELT = {-2: "Hostile", -1: "Cool", 0: "Neutral", 1: "Warm", 2: "Very warm"}


def tally(words: Iterable[str]) -> str:
    """"1 lover, 2 friends, 1 enemy", closest first; those who are nothing yet are not in it."""
    counts = Counter(words)
    said = []
    for told in bonds.ORDER:
        if counts[told] and told not in ("Neutral", bonds.STRANGER):
            one, many = bonds.COUNTED[told]
            said.append(f"{counts[told]} {u(one if counts[told] == 1 else many)}")
    return ", ".join(said)


def overview(session: cli.Session, status: queries.StatusResult, face: Callable[[str], str]) -> str:
    """Who thinks what of the character: everybody who feels something one by one, the others by name or number."""
    people = [npc for npc in queries.npcs(session.conn, campaign_id=session.campaign_id, wiki=session.wiki, player_id=session.player_id)
              if npc.gone != "vanished"]
    spoken = queries.spoken_with(session.conn, session.campaign_id, session.player_id)
    known = sorted(((word(npc, spoken), npc) for npc in people), key=lambda one: (bonds.ORDER.index(one[0]), -one[1].attitude, one[1].name))
    close = [(told, npc) for told, npc in known if told not in ("Neutral", bonds.STRANGER)]
    even = [npc.name for told, npc in known if told == "Neutral"]
    strangers = sum(told == bonds.STRANGER for told, _ in known)
    rows = "".join(_row(session, told, npc, face) for told, npc in close[:MOST])
    parts = [f'<p class="summe">{e(told[:1].upper() + told[1:])}.</p>' if (told := tally(one for one, _ in known)) else
             f'<p>{u("Nobody has made up their mind about you yet. What you do and say to people changes that.")}</p>']
    if rows:
        parts.append(f'<ul class="ansehen">{rows}</ul>')
    if len(close) > MOST:
        parts.append(f'<p class="wozu">{u("And {count} more, under People.", count=len(close) - MOST)}</p>')
    if even:
        parts.append(f'<p class="wozu">{e(u("Neutral: {names}.", names=", ".join(even)))}</p>')
    if strangers:
        parts.append(f'<p class="wozu">{u("Strangers: {count} people you have never dealt with.", count=strangers) if strangers > 1 else u("Stranger: one person you have never dealt with.")}</p>')
    return "".join(parts)


def _row(session: cli.Session, told: str, npc: queries.NpcView, face: Callable[[str], str]) -> str:
    since = rules.clock(npc.tie_since, session.content.start_minute_of_day)[0] if npc.tie and npc.tie_since is not None else None
    about = [u("dead")] if npc.gone else []
    about += [u("since day {day}", day=since)] if since else []
    last = f"<q>{e(bonds.to_you(npc.memories[-1]))}</q>" if npc.memories else ""
    return (f'<li data-k="regard-{e(npc.npc_id)}">{face(npc.npc_id)}<div><b>{e(npc.name)}</b> {badge(told)}'
            f"<small>{marks(npc.attitude)}{e(', '.join(about))}</small>" + (f"<p>{last}</p>" if last else "") + "</div></li>")
