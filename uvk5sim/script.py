"""Tiny scripting language: one command per line, '#' comments.

    wait 500            # milliseconds of virtual time
    key MENU            # tap (100 ms down), then 150 ms pause
    key F long          # hold 700 ms
    keys 1234           # tap each digit
    down F / up F       # hold / release
    shot out/home.png
"""
import os


def run_script(radio, text, outdir=".", log=print):
    for ln, line in enumerate(text.splitlines(), 1):
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        cmd, *a = line.split()
        if cmd == "wait":
            radio.run_ms(int(a[0]))
        elif cmd == "key":
            radio.tap(a[0], hold_ms=700 if "long" in a[1:] else 100)
        elif cmd == "keys":
            for ch in a[0]:
                radio.tap(ch)
        elif cmd == "down":
            radio.keypad.press(a[0])
        elif cmd == "up":
            radio.keypad.release(a[0])
        elif cmd == "shot":
            path = os.path.join(outdir, a[0])
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            radio.screenshot(path)
            log(f"shot {path}")
        else:
            raise ValueError(f"line {ln}: unknown command {cmd!r}")
