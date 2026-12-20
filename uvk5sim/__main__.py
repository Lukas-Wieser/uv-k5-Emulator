import argparse
import os


def main():
    if not os.environ.get("UVK5_NO_FAULTHANDLER"):
        import faulthandler
        try:
            faulthandler.enable(open("uv-k5-emulator-crash.log", "a"), all_threads=True)
        except OSError:
            faulthandler.enable()
    ap = argparse.ArgumentParser(prog="uvk5sim", description="UV-K5 (DP32G030) emulator")
    ap.add_argument("firmware", nargs="?", help="firmware (.bin, raw or packed); without it the live view starts empty")
    ap.add_argument("--eeprom", help="EEPROM image to preload (8 KB)")
    ap.add_argument("--run-ms", type=int, default=3000, help="virtual time to run")
    ap.add_argument("--script", help="script file (see uvk5sim/script.py)")
    ap.add_argument("--outdir", default=".", help="base directory for shots in scripts")
    ap.add_argument("--serve", type=int, nargs="?", const=8080, help="live view in the browser (port, default 8080)")
    ap.add_argument("--speed", type=float, default=1.0, help="live view speed factor (1 = real time)")
    ap.add_argument("--no-browser", action="store_true", help="live view: do not open the browser")
    ap.add_argument("--serial", help="live view: connect the UART to this COM port (e.g. COM11 of a com0com pair, for CHIRP)")
    ap.add_argument("--uart-tcp", type=int, help="live view: offer the UART on tcp://127.0.0.1:PORT")
    ap.add_argument("--bootloader", action="store_true", help="live view: start in bootloader mode (flash with k5 flash / build.py)")
    ap.add_argument("--uart-log", action="store_true", help="live view: log every UART transfer in the console")
    ap.add_argument("--shot", default="screen.png", help="PNG output of the display")
    args = ap.parse_args()
    from .firmware import load_firmware
    ee = open(args.eeprom, "rb").read() if args.eeprom else None
    fw = load_firmware(open(args.firmware, "rb").read()) if args.firmware else None
    if args.serve or args.bootloader or not args.firmware:        # double-click / no arguments: live view
        from .live import serve
        serve(None, args.serve or 8080, args.speed, fw=fw, fw_name=os.path.basename(args.firmware or ""),
              open_browser=not args.no_browser, eeprom=ee,
              serial_port=args.serial, uart_tcp=args.uart_tcp, bootloader=args.bootloader, uart_log=args.uart_log)
        return
    from .system import Radio
    r = Radio(fw, ee)
    r.run_ms(args.run_ms)
    if args.script:
        from .script import run_script
        run_script(r, open(args.script).read(), args.outdir)
    r.screenshot(args.shot)
    print(f"ran {r.m.cycles} cycles, screenshot: {args.shot}")


if __name__ == "__main__":
    main()
