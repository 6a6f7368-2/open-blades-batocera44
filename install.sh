#!/bin/bash
# Install the Open Blades theme on Batocera 44.
#   bash install.sh [--style default|carbon|glass]
# Everything goes under /userdata. uninstall.sh takes it all out again.
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
NAME=open-blades
THEME=/userdata/themes/$NAME
CFG=/userdata/system/configs/$NAME                   # this theme's own settings and the backup of yours
ES_DIR=/userdata/system/configs/emulationstation
SERVICE=/userdata/system/services/open_blades
LOG=/userdata/system/logs/open-blades.log
OWN=/userdata/open-blades-files                      # your own sounds, font and pictures
API=http://127.0.0.1:1234
STYLE=carbon

say() { echo "$*"; }
die() { echo "STOPPED: $*" >&2; exit 1; }

while [ $# -gt 0 ]; do
  case $1 in
    --style) STYLE=${2:-}; shift 2 || die "--style needs a name" ;;
    *) die "unknown option $1 (only --style default|carbon|glass)" ;;
  esac
done
case $STYLE in default|carbon|glass) ;; *) die "no style '$STYLE' (default, carbon or glass)" ;; esac

# --- checks: nothing is changed until they all pass
[ "$(id -u)" = 0 ] || die "run it as root (Batocera's normal SSH user)"
ver=$(cat /usr/share/batocera/batocera.version 2>/dev/null)
case $ver in 44|44[!0-9]*) ;; *) die "this package is for Batocera 44; this is '${ver:-not Batocera}'" ;; esac
[ -e /userdata/system/services/blades360_sync ] && die "this box already draws another Blades theme (its service blades360_sync). Nothing was changed."
[ -f "$HERE/theme/$NAME/theme.xml" ] || die "theme/$NAME is missing next to install.sh; unpack the whole archive"
for c in python3 rsvg-convert curl flock ffmpeg; do command -v $c >/dev/null || die "$c is missing"; done
python3 -c 'import numpy, PIL' 2>/dev/null || die "Python's numpy or Pillow is missing"
free=$(df -Pm /userdata | awk 'NR==2 {print $4}')
[ "${free:-0}" -ge 2000 ] || die "needs 2 GB free on /userdata, there is ${free:-?} MB"
curl -s -m 5 $API/caps >/dev/null || die "EmulationStation is not running (its local API does not answer)"
curl -s -m 5 $API/runningGame | grep -q "NO GAME RUNNING" || die "a game is running; quit it first"

# --- the files
say "Copying the theme to $THEME"
mkdir -p "$THEME" "$CFG" /userdata/system/services "$ES_DIR/scripts/game-start" "$ES_DIR/scripts/update-gamelists" /userdata/system/logs
cp -r "$HERE/theme/$NAME/." "$THEME/" || die "could not copy the theme"
rm -f "$THEME"/_inc/pages*/_state.json      # a reinstall draws every page again
cp "$HERE/files/es_settings.py" "$HERE/files/own-files.sh" "$HERE/uninstall.sh" "$CFG/" || die "could not copy the tools"
# your own files: the folder is made with a note in it, and what is already there is used
mkdir -p "$OWN"/sounds "$OWN"/font "$OWN"/pictures "$OWN"/logos "$OWN"/skin
cp "$HERE/YOUR-OWN-FILES.md" "$OWN/README.txt"
bash "$CFG/own-files.sh"; case $? in 0|3) ;; *) die "could not put the sounds and pictures in place" ;; esac
[ -s "$THEME/_inc/fonts/ui.ttf" ] || die "the font is missing: this box has no Cabin-Regular.ttf in es-theme-carbon"

# --- draw the pages for this box's systems (EmulationStation keeps running)
count=$(curl -s -m 10 $API/systems | python3 -c 'import json,sys; print(sum(1 for s in json.load(sys.stdin) if s.get("visible", True) not in (False, "false")))')
# each style needs one core and about 1.5 GB of memory: all three at once if the box has room, else one by one
avail=$(awk '/^MemAvailable/ {print int($2 / 1024)}' /proc/meminfo)
[ "${avail:-0}" -ge 1800 ] || die "needs about 2 GB of free memory to draw the pages, there is ${avail:-?} MB"
order="$STYLE $(printf '%s\n' default carbon glass | grep -vx "$STYLE" | tr '\n' ' ')"
together=1; [ "$avail" -ge 6000 ] && [ "$(nproc)" -ge 4 ] && together=3
# 20 s a page on a Ryzen 5 3600X
say "Drawing the pages: $count systems in 3 styles, about $(( (count * 20 * 3 / together + 59) / 60 )) minutes on a mid-range PC. Leave EmulationStation running."
WORK=$(mktemp -d /tmp/open-blades-install.XXXXXX)
cleanup() {   # also after Ctrl-C or a dropped SSH session: no drawing left running behind it
  local kids; kids=$(pgrep -P $$); local k grand=""
  for k in $kids; do grand="$grand $(pgrep -P "$k")"; done
  kill $kids $grand 2>/dev/null
  rm -rf "$WORK"
}
trap cleanup EXIT
trap 'exit 130' INT TERM HUP
draw() {   # its output goes to $WORK/<style>.out, its exit code to $WORK/<style>.rc
  python3 -u "$THEME/render/blades.py" "$THEME" --mode stack --style "$1" --if-changed > "$WORK/$1.out" 2>&1
  echo $? > "$WORK/$1.rc"
}
progress() {
  local s n line=""
  for s in $order; do n=$(grep -c "colour=" "$WORK/$s.out" 2>/dev/null); line="$line  $s ${n:-0}/$count"; done
  printf '\r%s ' "$line"
}
cd /tmp || exit 1
t0=$(date +%s)
if [ $together = 3 ]; then
  for s in $order; do draw "$s" & done
else
  (for s in $order; do draw "$s"; done) &
fi
while :; do
  done_n=$(ls "$WORK" | grep -c '\.rc$'); progress
  [ "$done_n" = 3 ] && break
  sleep 2
done
echo
for s in $order; do
  grep -v "colour=\|list ink:\|^launch " "$WORK/$s.out" >> "$LOG"
  rc=$(cat "$WORK/$s.rc")
  case $rc in 0|3|4) ;; *) die "drawing '$s' failed (exit $rc); see $LOG. Your theme setting was not changed." ;; esac
done
say "Drawn in $(( $(date +%s) - t0 )) s."

# --- keep them current: a boot service and two EmulationStation scripts
install -m 755 "$HERE/files/open_blades" "$SERVICE"
install -m 755 "$HERE/files/open-blades-tray.sh" "$ES_DIR/scripts/game-start/open-blades-tray.sh"
install -m 755 "$HERE/files/open-blades-update.sh" "$ES_DIR/scripts/update-gamelists/open-blades-update.sh"
batocera-services enable open_blades
# more room for the theme's pictures, on a box with the memory for it and no option of your own there
mem=$(awk '/^MemTotal/ {print int($2 / 1024)}' /proc/meminfo)
if [ -z "$(batocera-settings-get es.customsargs)" ] && [ "$mem" -ge 7000 ]; then
  batocera-settings-set es.customsargs "--max-vram 1000" && touch "$CFG/set-max-vram"
fi

# --- switch it on. EmulationStation must be stopped while its settings file changes, or it writes the old ones back.
# GameTransitionStyle: any other launch animation than "instant" zooms into the game's picture and skips the theme's launch
# screen; EnableSounds: the blade sounds.
say "Switching EmulationStation to the theme"
bash "$CFG/uninstall.sh" --with-es-stopped python3 "$CFG/es_settings.py" apply "$ES_DIR/es_settings.cfg" "$CFG/before.json" \
  string:ThemeSet=$NAME string:subset.bladestheme=$STYLE string:GameTransitionStyle=instant \
  bool:EnableSounds=true 'int:MaxVRAM=(keep)' || die "could not switch the theme on; pick it in User Interface Settings"
for i in $(seq 90); do curl -s -m 1 $API/caps >/dev/null 2>&1 && break; sleep 1; done
curl -s -m 3 $API/caps >/dev/null || die "EmulationStation did not come back; reboot, then check $LOG"
grep -q "name=\"ThemeSet\" value=\"$NAME\"" "$ES_DIR/es_settings.cfg" || die "the theme setting did not stick; pick $NAME in User Interface Settings"
say "Done. Style: $STYLE. Change it in User Interface Settings > Theme configuration > Blades theme."
