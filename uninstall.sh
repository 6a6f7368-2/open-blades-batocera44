#!/bin/bash
# Take the Open Blades theme out again and put your own theme settings back.
#   bash /userdata/system/configs/open-blades/uninstall.sh
set -u
NAME=open-blades
CFG=/userdata/system/configs/$NAME
ES_DIR=/userdata/system/configs/emulationstation
API=http://127.0.0.1:1234

# run a command while EmulationStation is stopped, then start it again (Batocera 44's own suspend and resume)
with_es_stopped() {
  local i rc
  if ! pidof emulationstation >/dev/null; then "$@"; return; fi
  timeout 20 /etc/init.d/S31emulationstation suspend >/dev/null
  for i in $(seq 60); do pidof emulationstation >/dev/null || break; sleep 0.5; done
  if pidof emulationstation >/dev/null; then
    rm -f /tmp/suspend.please
    echo "EmulationStation did not stop" >&2; return 1
  fi
  "$@"; rc=$?
  timeout 20 /etc/init.d/S31emulationstation resume >/dev/null || echo "EmulationStation did not start again; reboot" >&2
  return $rc
}
if [ "${1:-}" = "--with-es-stopped" ]; then shift; with_es_stopped "$@"; exit; fi

[ "$(id -u)" = 0 ] || { echo "run it as root" >&2; exit 1; }
[ -d "/userdata/themes/$NAME" ] || [ -d "$CFG" ] || { echo "the theme is not installed"; exit 0; }
if pidof emulationstation >/dev/null && ! curl -s -m 5 $API/runningGame | grep -q "NO GAME RUNNING"; then
  echo "a game is running; quit it first" >&2; exit 1
fi
batocera-services disable open_blades
pkill -f "system/services/open_blades" 2>/dev/null
pkill -f "themes/$NAME/render/blades.py" 2>/dev/null
rm -f /userdata/system/services/open_blades "$ES_DIR/scripts/game-start/open-blades-tray.sh" \
      "$ES_DIR/scripts/update-gamelists/open-blades-update.sh"
rmdir "$ES_DIR/scripts/game-start" "$ES_DIR/scripts/update-gamelists" "$ES_DIR/scripts" 2>/dev/null
if [ -f "$CFG/set-max-vram" ] && [ "$(batocera-settings-get es.customsargs)" = "--max-vram 1000" ]; then
  batocera-settings-set es.customsargs "" && sed -i '/^es\.customsargs=$/d' /userdata/system/batocera.conf
fi
if [ -f "$CFG/es_settings.py" ]; then
  with_es_stopped python3 "$CFG/es_settings.py" restore "$ES_DIR/es_settings.cfg" "$CFG/before.json" || exit 1
fi
rm -rf "/userdata/themes/$NAME" "$CFG"
rm -f /userdata/system/logs/open-blades.log /tmp/open-blades-*.lock
# the folder for your own files goes only if you put nothing in it
OWN=/userdata/open-blades-files
if [ -d "$OWN" ]; then
  if [ -z "$(find "$OWN" -type f ! -path "$OWN/README.txt" -print -quit)" ]; then rm -f "$OWN/README.txt"; find "$OWN" -depth -type d -empty -delete
  else echo "Your own files are still in $OWN."; fi
fi
echo "The theme is out and your theme settings are back."
