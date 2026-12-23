# pink-dawn-data

Observed dawn and dusk sky colour at Manly, NSW, measured from a public beach webcam
by an automated daily check. Sky numbers only: no images of people, no personal data.

`obs.json` maps a date (Sydney) to that morning's measurements:

- `colour_peak`, `colour_peak_min`: the most colourful frame (sky share x saturation) and when, in minutes from sunrise
- `colour_mean`, `blue_mean`, `pink_mean`, `orange_mean`: window means, 30 min before sunrise to sunrise
- `strip`: the sky's actual colour above the horizon, `minutes:#rrggbb` pairs joined by `;`
- `sat` (since 10 Dec 2026): Himawari-9 cloud at dawn and the v6 score built from it

`dusk.json` (since 10 Dec 2026) maps a date to that evening's measurements, from the same east-facing camera.
It looks away from the setting sun, so it sees cloud over the sea lit from behind it and, on clear evenings,
the pink band just above the sea horizon:

- `soft_pink_peak`, `soft_pink_min`: the most pastel-pink frame (mauve to rose, from saturation 0.05) and when, in minutes from sunset
- `soft_series`: soft pink per frame, `minutes:value` pairs, 15 min before to 25 min after sunset
- `strip`: the sky's actual colour above the horizon over the same window
- `sat`: Himawari-9 cloud just after sunset and 70 min before it, and the v6 score built from it

`nowcast.json` (since 23 Dec 2026): tonight's sunset satellite check, written by the GitHub Actions workflow
`sunset-check.yml` every 10 minutes from 3 hours to 50 minutes before sunset (`tools/dusk_nowcast.py`, Himawari-9
cloud from NOAA's public bucket). `nowcast-log.csv` keeps every check.

Read by the Pink Dawn Workbench (app.viz.net.au/Manly-Swim/dawn_workbench.html).
