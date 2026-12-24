#!/usr/bin/env python3
"""Change single EmulationStation settings, and put them back later. Run it only while EmulationStation is stopped: it
rewrites the file from memory. The other settings in the file (some hold passwords) are kept as they are, never printed.
  es_settings.py apply FILE BACKUP.json type:name=value ...
  es_settings.py restore FILE BACKUP.json"""
import json, os, sys
import xml.etree.ElementTree as ET

KEEP = "(keep)"      # apply: only record the value, for a setting EmulationStation itself may change because of us


def load(path):
    try:
        root = ET.parse(path).getroot()
    except FileNotFoundError:
        return ET.Element("config")
    return root


def put(root, kind, name, value):
    """value None = remove it (EmulationStation then uses its default)"""
    for e in [e for e in root if e.get("name") == name]:
        root.remove(e)
    if value is not None:
        ET.SubElement(root, kind, {"name": name, "value": value})


def save(root, path):
    ET.indent(root, "\t")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    mode = os.stat(path).st_mode & 0o777 if os.path.exists(path) else 0o644
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "wb") as f:
        f.write(b'<?xml version="1.0"?>\n' + ET.tostring(root) + b"\n")
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def main():
    cmd, path, backup = sys.argv[1:4]
    root = load(path)
    if cmd == "apply":
        want = [(kv.split(":", 1)[0], *kv.split(":", 1)[1].split("=", 1)) for kv in sys.argv[4:]]
        now = {e.get("name"): [e.tag, e.get("value")] for e in root}
        # a second install keeps the values from before the first one
        old = json.load(open(backup)) if os.path.exists(backup) else {}
        os.makedirs(os.path.dirname(backup), exist_ok=True)
        with open(backup, "w") as f:
            json.dump({**{n: now.get(n) or [k, None] for k, n, _ in want}, **old}, f, indent=1)
        for k, n, v in want:
            if v != KEEP:
                put(root, k, n, v)
    elif cmd == "restore":
        old = json.load(open(backup)) if os.path.exists(backup) else {"ThemeSet": ["string", None]}
        ours = any(e.get("name") == "ThemeSet" and e.get("value") == "open-blades" for e in root)
        for n, (k, v) in old.items():
            if n == "ThemeSet" and not ours:      # another theme picked since then stays
                continue
            if n == "MaxVRAM" and not any(e.get("name") == n and e.get("value") == "1000" for e in root):
                continue                          # not the value EmulationStation saved from our --max-vram 1000
            put(root, k, n, v)
    else:
        raise SystemExit(__doc__)
    save(root, path)


main()
