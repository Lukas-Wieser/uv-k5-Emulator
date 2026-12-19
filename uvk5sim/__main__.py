import argparse
from .system import Radio


def main():
    ap = argparse.ArgumentParser(prog="uvk5sim", description="UV-K5 (DP32G030) emulator")
    ap.add_argument("firmware", help="raw firmware image (.bin, loaded at 0x0)")
    ap.add_argument("--eeprom", help="EEPROM image to preload (8 KB)")
    ap.add_argument("--run-ms", type=int, default=3000, help="virtual time to run")
    ap.add_argument("--script", help="script file (see uvk5sim/script.py)")
    ap.add_argument("--outdir", default=".", help="base directory for shots in scripts")
    ap.add_argument("--serve", type=int, nargs="?", const=8080, help="live view in the browser (port, default 8080)")
    ap.add_argument("--speed", type=float, default=1.0, help="live view speed factor (1 = real time)")
    ap.add_argument("--shot", default="screen.png", help="PNG output of the display")
    args = ap.parse_args()
    fw = open(args.firmware, "rb").read()
    ee = open(args.eeprom, "rb").read() if args.eeprom else None
    r = Radio(fw, ee)
    if args.serve:
        from .live import serve
        serve(r, args.serve, args.speed)
        return
    r.run_ms(args.run_ms)
    if args.script:
        from .script import run_script
        run_script(r, open(args.script).read(), args.outdir)
    r.screenshot(args.shot)
    print(f"ran {r.m.cycles} cycles, screenshot: {args.shot}")


main()
