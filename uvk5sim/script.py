"""Tiny scripting language: one command per line, '#' comments.

    wait 500            # milliseconds of virtual time
    key MENU            # tap (100 ms down), then 150 ms pause
    key F long          # hold 700 ms
    keys 1234           # tap each digit
    down F / up F       # hold / release
    rssi -80            # fixed RSSI in dBm (off = noise floor)
    zvei 12345 [dBm] [function]    # 5-tone sequence, P = pause; function: feuer, probe,
                        # zivilalarm, warnung, entwarnung (double tone after it)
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
        elif cmd == "rssi":
            radio.bk4819.rssi_override = None if a[0] == "off" else int(a[0])
        elif cmd == "zvei":
            radio.send_zvei(a[0], dbm=int(a[1]) if len(a) > 1 else -70, function=a[2] if len(a) > 2 else None)
        elif cmd == "shot":
            path = os.path.join(outdir, a[0])
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            radio.screenshot(path)
            log(f"shot {path}")
        else:
            raise ValueError(f"line {ln}: unknown command {cmd!r}")
