---
type: Region
title: The Salt Coast
description: The flat western coast of salt pans and trading cities, five days from the lake.
status: draft
valar:
  climate:
    autumn:
      about: Gales and spring tides; the herring fleet comes in, the grain ships go out, and the dykes are watched
        at night
      weather:
      - {up_to: 5, name: 'Clear after rain, a hard light'}
      - {up_to: 10, name: 'Fog until noon, bells from the ships', perception: -3}
      - {up_to: 15, name: Rain driving flat over the dykes, perception: -1}
      - {up_to: 18, name: 'A gale from the sea, no ship leaves', perception: -2, travel: 1.25}
      - {up_to: 20, name: 'A storm tide, the sea against the dykes', perception: -3, checks: -1, travel: 2.0}
    winter:
      about: Mild, wet and dark; ships laid up, sailors without pay in every tavern, balls in the great houses
      weather:
      - {up_to: 5, name: Still and grey}
      - {up_to: 11, name: Drizzle that never quite stops, perception: -1}
      - {up_to: 16, name: Dense fog off the flats, perception: -4, travel: 1.25}
      - {up_to: 18, name: 'Wet snow, gone by evening', perception: -1}
      - {up_to: 20, name: A winter gale, perception: -3, checks: -1, travel: 1.5}
    spring:
      about: The first ships leave with flags and debts; geese by the thousand, salt washers hired by the day
      weather:
      - {up_to: 8, name: Bright with a stiff breeze}
      - {up_to: 13, name: Sun and quick showers}
      - {up_to: 17, name: 'Sea fog, cold on the skin', perception: -3}
      - {up_to: 20, name: A blow from the north-west, perception: -1, travel: 1.25}
    summer:
      about: The salt pans blaze white, the harbour stinks, and the fair fills the city with every tongue there
        is
      weather:
      - {up_to: 10, name: 'Sun, wind and gulls'}
      - {up_to: 14, name: Heat shimmering over the salt, perception: -1}
      - {up_to: 17, name: 'Haze, the sea like lead'}
      - {up_to: 19, name: Warm rain}
      - {up_to: 20, name: 'A thunderstorm far out, ships running in', perception: -1, checks: -1, travel: 1.25}
  aliases: [Salzkueste, the coast]
---
The coast of the [League](/maechte/league.md): dykes, salt pans, fishing villages, and [Meerwacht](/orte/meerwacht.md), the richest
city anyone here has seen. Off the shore lies [Grauwerder](/orte/grauwerder.md) with its shipyards and prison hulks. No prince
rules here; the League's council does, and it can be bought into.

The Salt Road to the lake country carries salt one way and crystals the other, and robbers along it.
