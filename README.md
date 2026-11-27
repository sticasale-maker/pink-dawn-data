# pink-dawn-data

Observed dawn sky colour at Manly, NSW, measured each morning from a public beach webcam
by an automated daily check. Sky numbers only: no images of people, no personal data.

`obs.json` maps a date (Sydney) to that morning's measurements:

- `colour_peak`, `colour_peak_min`: the most colourful frame (sky share x saturation) and when, in minutes from sunrise
- `colour_mean`, `blue_mean`, `pink_mean`, `orange_mean`: window means, 30 min before sunrise to sunrise
- `strip`: the sky's actual colour above the horizon, `minutes:#rrggbb` pairs joined by `;`

Read by the Pink Dawn Workbench (app.viz.net.au/Manly-Swim/dawn_workbench.html).
