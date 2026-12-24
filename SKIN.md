# Blade sets

A blade set is a folder of PNG pieces and a `skin.json`. The theme's own three are in `theme/open-blades/_inc/skin/`, made by
`art/draw_skin.py`. To make another one, change the numbers in that script and run it (it needs Python with numpy and
Pillow), or draw the pieces yourself:

    python3 art/draw_skin.py MY_FOLDER

Put `MY_FOLDER/default`, `carbon` or `glass` into `/userdata/open-blades-files/skin/` and reboot.

## The pieces

All are drawn on a 3840 x 2160 screen and cut to a box; `skin.json` says where each box goes (`pieces`: `x0`, `y0`, `w`, `h`
in those pixels, all even).

| Piece | What it is |
|---|---|
| `grey_l1`, `grey_l0` | the two blades left of the one in front, `l0` next to it, without color and text |
| `grey_r0`, `grey_r1`, `grey_r2` | the three blades on the right, `r0` next to the page |
| `active_lo`, `active_hi` | the blade in front, twice: its colored part in a 25% and in a 75% gray. The theme works out every system's color from the two |
| `jewel_t` | where the colored part is (alpha), and how far down it (gray, 0 at its top to white at its end) |
| `wing_l`, `wing_r` | the panel behind the blades, out to the screen's edge |
| `fill_l`, `fill_r` | the flat part of the wings (alpha) |
| `shadow_l` | the shadow over the top of the left blades |
| `hl_l`, `hl_r` | where the front blade's color shines on the others at the bottom (alpha) |

The front blade's inner edge is at x = 258 and the first right blade's at x = 1701 in the middle of a 1920-wide screen. A set
that is a few pixels off is moved to fit.

## skin.json

- `greys`: the two grays of `active_lo` and `active_hi`, 0 to 1.
- `jewel`: the color of the colored part from top to bottom (`pos`, `rgb`, `opacity`), drawn for `reference_colour`. Other
  systems' colors take the same steps.
- `palette_colour`: what `reference_colour` becomes in this style.
- `blades`: how the style changes a color, by hue: pairs of a color as it is (`jewel_ref`, `hl_ref`) and as this style shows it
  (`jewel`, `hl`).
- `wing_fill`: the brightness of the wings' flat part, 0 to 255.
- `captions`: where each blade's name starts (the corner at the top of its first letter), on a 1920-wide screen, and its size.
