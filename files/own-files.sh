#!/bin/bash
# Put your own files into the Open Blades theme: whatever is in /userdata/open-blades-files is used in place of the
# theme's own, and a file you take out again brings the theme's own back. The theme's service runs this at boot and after
# "Update gamelists", then draws the pages again if they need it.
#   bash own-files.sh        prints what it used; exit 3 = something changed
THEME=/userdata/themes/open-blades
OWN=/userdata/open-blades-files
I=$THEME/_inc
CARBON=/usr/share/emulationstation/themes/es-theme-carbon/art/fonts/Cabin-Regular.ttf
SOUNDS="blade_1 blade_2 blade_3 blade_4 open move select menu"
PICTURES="button-a button-a-off button-b button-b-off start select star star-empty profile startup"
[ -d "$I/default" ] || { echo "no theme in $THEME" >&2; exit 1; }
WORK=$(mktemp -d /tmp/open-blades-own.XXXXXX) || exit 1
trap 'rm -rf "$WORK"' EXIT
mkdir -p "$WORK/sounds" "$WORK/pictures" "$WORK/fonts" "$WORK/logos" "$WORK/skin-own" "$I/sounds" "$I/pictures" "$I/fonts" "$I/logos" "$I/skin-own"
used() { echo "yours: $1"; }
skip() { echo "SKIPPED $1: $2"; }

# FOLDER NAME EXT...: your file of that name, whatever the case of its ending
find_own() {
  local d=$1 n=$2 e; shift 2
  for e in "$@"; do find "$OWN/$d" -maxdepth 1 -type f -iname "$n.$e" 2>/dev/null; done | sort | head -1
}

for n in $SOUNDS; do
  cp "$I/default/sounds/$n.wav" "$WORK/sounds/$n.wav"
  f=$(find_own sounds "$n" wav mp3 ogg flac m4a wma); [ -n "$f" ] || continue
  # any format and rate: EmulationStation gets 48 kHz 16-bit stereo
  if ffmpeg -v error -y -i "$f" -map_metadata -1 -fflags +bitexact -ar 48000 -ac 2 -c:a pcm_s16le "$WORK/own.wav" </dev/null 2>/dev/null; then
    mv "$WORK/own.wav" "$WORK/sounds/$n.wav"; used "${f#$OWN/}"
  else skip "${f#$OWN/}" "not a sound file ffmpeg can read"; fi
done
# one blade sound is enough: the other three then use it too
b1=$(find_own sounds blade_1 wav mp3 ogg flac m4a wma)
if [ -n "$b1" ]; then
  for n in blade_2 blade_3 blade_4; do
    [ -n "$(find_own sounds $n wav mp3 ogg flac m4a wma)" ] || cp "$WORK/sounds/blade_1.wav" "$WORK/sounds/$n.wav"
  done
fi

for n in $PICTURES; do
  [ -f "$I/default/pictures/$n.png" ] && cp "$I/default/pictures/$n.png" "$WORK/pictures/$n.png"
  f=$(find_own pictures "$n" png jpg jpeg webp bmp); [ -n "$f" ] || continue
  if python3 -c 'import sys; from PIL import Image
im = Image.open(sys.argv[1]).convert("RGBA"); im.thumbnail((1920, 1080), Image.LANCZOS); im.save(sys.argv[2])' "$f" "$WORK/pictures/$n.png" 2>/dev/null; then used "${f#$OWN/}"
  else skip "${f#$OWN/}" "not a picture"; fi
done

cp "$CARBON" "$WORK/fonts/ui.ttf"
f=$(find "$OWN/font" -maxdepth 1 -type f \( -iname '*.ttf' -o -iname '*.otf' \) 2>/dev/null | sort | head -1)
if [ -n "$f" ]; then
  if python3 -c 'import sys; from PIL import ImageFont; f = ImageFont.truetype(sys.argv[1], 40)
sys.exit(0 if all(f.getlength(c) > 0 and f.getmask(c).getbbox() for c in "AHagx09") else 1)' "$f" 2>/dev/null; then cp "$f" "$WORK/fonts/ui.ttf"; used "${f#$OWN/}"
  else skip "${f#$OWN/}" "not a font with Latin letters and numbers"; fi
fi

while IFS= read -r f; do
  cp "$f" "$WORK/logos/$(basename "$f" | tr '[:upper:]' '[:lower:]')"; used "${f#$OWN/}"
done < <(find "$OWN/logos" -maxdepth 1 -type f \( -iname '*.svg' -o -iname '*.png' \) 2>/dev/null | sort)

for st in default carbon glass; do
  [ -f "$OWN/skin/$st/skin.json" ] || continue
  if m=$(python3 -c 'import json, os, sys
d = sys.argv[1]; m = json.load(open(d + "/skin.json")); want = json.load(open(sys.argv[2] + "/skin.json"))
gone = [k for k in want if k not in m and k not in ("version", "drawn_by")]
gone += [n + ".png" for n in want["pieces"] if n not in m.get("pieces", {}) or not os.path.exists(f"{d}/{n}.png")]
print(", ".join(gone)); sys.exit(1 if gone else 0)' "$OWN/skin/$st" "$I/skin/$st" 2>/dev/null); then
    cp -r "$OWN/skin/$st" "$WORK/skin-own/$st"; used "skin/$st"
  else skip "skin/$st" "missing ${m:-a readable skin.json}"; fi
done

changed=0
for d in sounds pictures fonts logos skin-own; do
  diff -rq "$WORK/$d" "$I/$d" >/dev/null 2>&1 && continue
  rm -rf "$I/$d" && cp -r "$WORK/$d" "$I/$d" || exit 1
  changed=3
done
exit $changed
