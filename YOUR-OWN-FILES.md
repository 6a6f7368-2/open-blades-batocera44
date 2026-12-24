# Use your own files in Open Blades

Open Blades comes with its own sounds, pictures and font. If you have the original ones from a console you own, or others you
like better, put them in this folder on your Batocera box:

    /userdata/open-blades-files        (on your network: \\BATOCERA\share\open-blades-files)

Then **reboot**, or choose Game Settings > Update gamelists. EmulationStation restarts once when your files are in, never while
a game runs. With only new sounds that takes about two minutes. A new font, picture, logo or blade set makes the theme draw all
its pages again in the background first: about a minute per system.

A file you leave out keeps the theme's own version. To go back, take your file out and reboot. Nothing you put here is ever
uploaded or changed.

The theme cannot give you the original files or tell you where to download them: they belong to Microsoft. Only use copies you
are allowed to have, and do not share a package with them in it.

## sounds/

WAV, MP3, OGG, FLAC, M4A or WMA. Short ones work best (under a second).

| File name | When it plays |
|---|---|
| `blade_1` to `blade_4` | moving to the next blade; the four take turns. With only `blade_1`, all blades use it |
| `open` | a game list opens |
| `move` | moving up and down in a game list |
| `select` | a game starts |
| `menu` | the menu opens |

Example: `sounds/blade_1.wav`

## font/

One `.ttf` or `.otf` file, with any name. It is used everywhere: blades, pages, lists and menus.

## pictures/

PNG (best, with a transparent background), JPG, WEBP or BMP.

| File name | What it is |
|---|---|
| `startup` | the picture while EmulationStation starts, on black; up to about 840 x 500 |
| `button-a`, `button-b` | the round buttons in the hints; square, 50 x 50 or larger |
| `button-a-off`, `button-b-off` | the same buttons when they do nothing |
| `start`, `select` | the small buttons in front of "Menu" and "Options" |
| `profile` | the picture on the player card when you are not signed in to RetroAchievements; square |
| `star`, `star-empty` | the stars of a game's rating |

Example: `pictures/startup.png`

## logos/

A system's logo as SVG or PNG, named as EmulationStation names the system's theme: `snes.svg`, `psx.png`, `megadrive.svg`.

## skin/

The blades themselves, for people who draw: a folder `default`, `carbon` or `glass` with a set of pieces. The format is
described in `SKIN.md` in the package.

## If something does not show up

The log says which files were used and which were skipped, and why:

    cat /userdata/system/logs/open-blades.log
