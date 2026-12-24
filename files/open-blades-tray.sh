#!/bin/bash
# EmulationStation game-start script for the Open Blades theme. While the game runs it redraws the launched
# system's page content (the tray's "last played", the picture, the stat rows, the gamer card), so the page is current
# when you come back. EmulationStation records a game only after it ends, so the game comes from the arguments:
# ROM path, ROM name, game name.
THEME=/userdata/themes/open-blades
LOG=/userdata/system/logs/open-blades.log
ES_CFG=/userdata/system/configs/emulationstation/es_settings.cfg
rom=$1 game=$3
grep -q 'name="ThemeSet" value="open-blades"' "$ES_CFG" 2>/dev/null || exit 0
[ -f "$THEME/render/blades.py" ] || exit 0
case $rom in /userdata/roms/*/*) sys=${rom#/userdata/roms/}; sys=${sys%%/*} ;; *) exit 0 ;; esac
[ -n "$game" ] || exit 0
(
  # a system shown inside another one (PrBoom in Ports): that page lists the game too
  group=$(curl -s -m 10 http://127.0.0.1:1234/systems | python3 -c '
import json, sys
print(next((s.get("group") or "" for s in json.load(sys.stdin) if s["name"] == sys.argv[1]), ""))' "$sys" 2>/dev/null)
  also=(); [ -n "$group" ] && [ "$group" != "$sys" ] && also=(--last-played-rom "$group=$rom")
  cd /tmp
  exec 9>/tmp/open-blades-tray.lock
  flock -w 600 9 || exit 0
  # the style in use first (it is the one shown when the game ends), then the other two
  first=$(grep -o 'subset.bladestheme" value="[a-z]*"' "$ES_CFG" | sed 's/.*value="//; s/"//')
  case $first in carbon|glass) ;; *) first=default ;; esac
  for style in $first $(printf '%s\n' default carbon glass | grep -vx "$first"); do
    if ! out=$(nice -n 19 python3 "$THEME/render/blades.py" "$THEME" --mode stack --style $style \
               --cards-only --only "$sys,${group:-$sys},auto-allgames,auto-favorites" --last-played "$sys=$game" \
               --last-played "auto-allgames=$game" --last-played-rom "$sys=$rom" \
               --last-played-rom "auto-allgames=$rom" --last-played-rom "auto-favorites=$rom" "${also[@]}" --all-if-ra-changed 2>&1); then
      echo "$(date -Is) ERROR tray $style $sys: $(echo "$out" | tail -2 | tr '\n' ' ')" >> "$LOG"
    fi
  done
  echo "$(date -Is) tray: $sys -> $game" >> "$LOG"
) </dev/null >/dev/null 2>&1 &
exit 0
