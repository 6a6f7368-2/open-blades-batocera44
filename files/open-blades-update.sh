#!/bin/bash
# EmulationStation runs this when you choose "Update gamelists": check whether the pages need a redraw.
grep -q 'name="ThemeSet" value="open-blades"' /userdata/system/configs/emulationstation/es_settings.cfg 2>/dev/null || exit 0
( sleep 20; bash /userdata/system/services/open_blades start ) </dev/null >/dev/null 2>&1 &
exit 0
