# Open Blades

A theme for [Batocera](https://batocera.org) 44 in the style of the first Xbox 360 dashboard: every system is a curved blade,
and moving left and right slides the next one in. For PCs with a 16:9 screen.

![A system page in the Carbon style](screenshots/carbon.png)

Everything in it was drawn or written for this theme, or comes with Batocera already. **It contains no files from an Xbox
360**: no sounds, no font, no pictures. It is a look-alike, so it is close but not identical. If you have the originals from a
console you own, you can [add your own files](YOUR-OWN-FILES.md).

This is a fan project. It is not made, approved or supported by Microsoft. Xbox and Xbox 360 are Microsoft's trademarks.

## Install

You need Batocera 44, about 2 GB of free memory and 2 GB of free disk space.

1. Open a terminal on your Batocera box over SSH (user `root`, password `linux` unless you changed it).
2. Quit any game, but leave EmulationStation running.
3. Run these commands:

```bash
cd /userdata
curl -LO https://github.com/6a6f7368-2/open-blades-batocera44/releases/latest/download/open-blades-batocera44.tar.gz
tar xzf open-blades-batocera44.tar.gz
bash open-blades-batocera44/install.sh
```

No internet on the box? Download `open-blades-batocera44.tar.gz` from the
[latest release](https://github.com/6a6f7368-2/open-blades-batocera44/releases/latest) on another computer, copy it to the
box's `share` folder (that is `/userdata`), and skip the `curl` line.

The installer draws a page for each of your systems in all three styles, then restarts EmulationStation with the theme on. Ten
systems took about 4 minutes in testing (Ryzen 5 3600X, 8 threads). With less than 6 GB of free memory or fewer than 4 cores
it draws one style at a time, which takes up to three times as long.

`install.sh --style default` (silver) or `--style glass` starts with another style. Without it you get Carbon (charcoal).
Afterwards you can delete the `open-blades-batocera44` folder and the archive.

## Styles

Change the style any time in User Interface Settings > Theme configuration > Blades theme.

| Default | Glass |
|---|---|
| ![The Default style](screenshots/default.png) | ![The Glass style](screenshots/glass.png) |

The menus follow the style, or stay silver, gold or charcoal:

![The main menu in the Carbon style](screenshots/menu.png)

The other options there are the moving background (a slow swirl, rings, one ring when a page opens, or off) and the game cover
on a list's video.

## Closer to the original

Put your own sounds, font, button pictures, start-up picture, logos or blade art into the `open-blades-files` folder on the
`share` and reboot. [YOUR-OWN-FILES.md](YOUR-OWN-FILES.md) has the exact file names and steps, and [SKIN.md](SKIN.md) describes
the blade art. This project does not provide or link to Microsoft's files. Please do not post them in the issues here either.

## Good to know

- **New systems need new pages.** After you add games for a system you did not have before, choose Game Settings > Update
  gamelists, or reboot. The theme draws its pages in the background, about a minute per system in total, and restarts
  EmulationStation once, never while a game runs. Until then a new system has a plain page. The log is
  `/userdata/system/logs/open-blades.log`.
- **The tray** shows the last game you played on that system. The play counts next to it catch up one game later.
- **The player card** shows your RetroAchievements name and picture if you are signed in to RetroAchievements in Batocera, else
  "Player 1", with your totals. For your points and rank too, put your RetroAchievements Web API key in
  `/userdata/system/configs/open-blades/ra-webapi.key`.
- **What the installer changes** outside its own files: in EmulationStation the theme, the Blades style, "navigation sounds" on
  (for the blade sounds) and "game launch transition" to instant (any other one skips the launch screen with the controller
  shortcuts). On a PC with 8 GB of memory or more, also `es.customsargs=--max-vram 1000` in `batocera.conf`, so the pages stay
  loaded.
- **What has been tested:** version 1.0 was installed, used and removed on a stock Batocera 44 system in a test setup, with a
  keyboard and without a graphics card. It has not been tried on a real PC with a TV and a controller yet. If something is
  wrong on yours, open an issue and say which PC, graphics card and screen you have.

## Uninstall

```bash
bash /userdata/system/configs/open-blades/uninstall.sh
```

This removes the theme and puts those settings back as they were. Files you put in `open-blades-files` stay.

## Where everything comes from

| Part | Source |
|---|---|
| Blades, background, buttons, icons, controller, start-up picture | drawn by the scripts in `art/` and `theme/open-blades/render/` |
| Sounds | computed by `art/draw_sounds.py`; no recordings |
| Descriptions of the systems | written for this theme |
| Font | Cabin (SIL Open Font License), used from Batocera's own es-theme-carbon |
| System logos | used from es-theme-carbon on your box; they are not in the download and belong to their owners |
| Menu icons | Font Awesome Free (SIL Open Font License), used from Batocera's xemu |

The code, drawings, sounds and texts are under the [MIT license](LICENSE). The system logos you see in the screenshots are not
covered by it: they are from [es-theme-carbon](https://github.com/fabricecaruso/es-theme-carbon) (CC BY-NC-SA) and belong to
their owners.
