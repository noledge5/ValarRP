---
type: Region
title: The Eastwall
description: The great range that cuts Valar in two from north to south; four passes, all of them with a toll.
status: draft
valar:
  climate:
    autumn:
      about: Cattle come down with bells and flowers; the high passes close one by one
      weather:
      - {up_to: 8, name: 'Clear, sharp light'}
      - {up_to: 13, name: Cloud on the passes, perception: -2, travel: 1.25}
      - {up_to: 17, name: 'Snow above, rain below', travel: 1.5}
      - {up_to: 20, name: Storm on the ridge, checks: -2, travel: 2.0}
    winter:
      about: Only the lowest pass stays open, on foot, with a guide
      weather:
      - {up_to: 7, name: Clear and deadly cold, checks: -1}
      - {up_to: 13, name: Snowfall, perception: -2, travel: 2.0}
      - {up_to: 17, name: 'Warm wind, avalanches', travel: 2.0}
      - {up_to: 20, name: Blizzard, perception: -4, checks: -2, travel: 3.0}
    spring:
      about: Snow below, avalanches above; the first carts wait for weeks
      weather:
      - {up_to: 9, name: 'Bright, wet snow', travel: 1.5}
      - {up_to: 15, name: 'Warm wind, avalanches', travel: 2.0}
      - {up_to: 20, name: Late snowfall, perception: -2, travel: 1.5}
    summer:
      about: Flowers, cold nights and thunder most afternoons
      weather:
      - {up_to: 9, name: Clear}
      - {up_to: 14, name: Cloud on the passes, perception: -2}
      - {up_to: 20, name: Thunder on the ridge, checks: -1, travel: 1.5}
  aliases: [the Wall mountains]
---
Peaks nobody has climbed, with ice on them all year. Everything that goes from west to east goes over a pass of the
[Toll Cantons](/maechte/toll-cantons.md) or round by sea, which takes months. In the southern part the shafts of
[Karsthold](/maechte/karsthold.md) go deeper than any others.
