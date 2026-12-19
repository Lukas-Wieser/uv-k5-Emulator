"""Entry point for the packaged exe (PyInstaller): starts the live view, opens the browser."""
import sys


def diag_machine(mode):
    """Bisect helper: step through what Machine.__init__ does."""
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS
    print("mode", mode, flush=True)
    if mode == "import":
        import uvk5sim.machine  # noqa: F401
        print("imported uvk5sim.machine", flush=True)
        uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        uc.mem_map(0, 0x10000)
        print("mem_map ok after import", flush=True)
    elif mode == "machine":
        from uvk5sim.machine import Machine
        fw = open("tests/fw/pager-main.bin", "rb").read()
        print("creating Machine", flush=True)
        Machine(fw)
        print("Machine ok", flush=True)
    elif mode == "radio":
        from uvk5sim.system import Radio
        fw = open("tests/fw/pager-main.bin", "rb").read()
        print("creating Radio", flush=True)
        Radio(fw)
        print("Radio ok", flush=True)
    elif mode == "radio-lf":
        from uvk5sim.firmware import load_firmware
        from uvk5sim.system import Radio
        fw = load_firmware(open("tests/fw/pager-main.bin", "rb").read())
        print("creating Radio (load_firmware)", flush=True)
        Radio(fw, None)
        print("Radio ok", flush=True)
    elif mode == "radio-run":
        from uvk5sim.system import Radio
        fw = open("tests/fw/pager-main.bin", "rb").read()
        r = Radio(fw)
        print("Radio ok, running", flush=True)
        r.run_ms(10)
        print("run ok", flush=True)
        r.run_ms(500)
        print("run 500 ok", flush=True)
        r.screenshot("s2.png")
        print("screenshot ok", flush=True)
    elif mode == "argparse-radio":
        import argparse
        ap = argparse.ArgumentParser()
        ap.add_argument("firmware", nargs="?")
        ap.parse_args(["tests/fw/pager-main.bin"])
        from uvk5sim.system import Radio
        Radio(open("tests/fw/pager-main.bin", "rb").read())
        print("argparse-radio ok", flush=True)
    elif mode == "main":
        sys.argv = ["sim", "tests/fw/pager-main.bin", "--run-ms", "100", "--shot", "s.png"]
        from uvk5sim.__main__ import main
        main()
        print("main ok", flush=True)
    elif mode == "steps":
        uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        for name, addr, size in (("flash", 0, 0x10000), ("sram", 0x20000000, 0x4000), ("exc", 0xFFFF0000, 0x1000)):
            print("map", name, flush=True)
            uc.mem_map(addr, size)
        print("steps ok", flush=True)


def diag():
    import ctypes
    import unicorn
    from unicorn import unicorn_const
    import unicorn.unicorn_py3.unicorn as u
    print("python", sys.version, "frozen", getattr(sys, "frozen", False), "meipass", getattr(sys, "_MEIPASS", None))
    print("unicorn", getattr(unicorn, "__version__", "?"), "binding file", u.__file__)
    lib = getattr(u, "_uc", None)
    print("lib", lib, getattr(lib, "_name", None))
    try:
        print("uc_version", unicorn.uc_version())
    except Exception as e:
        print("uc_version failed", e)
    import os
    base = getattr(sys, "_MEIPASS", os.path.dirname(unicorn.__file__))
    for root, _, files in os.walk(base):
        for f in files:
            if "unicorn" in f.lower() and f.lower().endswith((".dll", ".pyd")):
                print("found", os.path.join(root, f), os.path.getsize(os.path.join(root, f)))
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS
    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
    print("Uc created", flush=True)
    uc.mem_map(0, 0x10000)
    print("mem_map ok", flush=True)


if __name__ == "__main__":
    if "--diag" in sys.argv and len(sys.argv) > sys.argv.index("--diag") + 1:
        diag_machine(sys.argv[sys.argv.index("--diag") + 1])
    elif "--diag" in sys.argv:
        diag()
    else:
        from uvk5sim.__main__ import main
        main()
