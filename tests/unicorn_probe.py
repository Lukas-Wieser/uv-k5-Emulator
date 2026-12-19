import sys, subprocess
CASES = {
 "main-thread mclass": "from unicorn import *\nu=Uc(UC_ARCH_ARM,UC_MODE_THUMB|UC_MODE_MCLASS)\nu.mem_map(0,0x10000)\nu.mem_map(0x20000000,0x4000)\nprint('ok')",
 "main-thread plain thumb": "from unicorn import *\nu=Uc(UC_ARCH_ARM,UC_MODE_THUMB)\nu.mem_map(0,0x10000)\nprint('ok')",
 "sub-thread mclass": "import threading\nfrom unicorn import *\ndef f():\n    u=Uc(UC_ARCH_ARM,UC_MODE_THUMB|UC_MODE_MCLASS)\n    u.mem_map(0,0x10000)\n    print('ok')\nt=threading.Thread(target=f);t.start();t.join()",
 "sub-thread big stack": "import threading\nthreading.stack_size(64<<20)\nfrom unicorn import *\ndef f():\n    u=Uc(UC_ARCH_ARM,UC_MODE_THUMB|UC_MODE_MCLASS)\n    u.mem_map(0,0x10000)\n    print('ok')\nt=threading.Thread(target=f);t.start();t.join()",
 "mem_map 0x1000 aligned high": "from unicorn import *\nu=Uc(UC_ARCH_ARM,UC_MODE_THUMB|UC_MODE_MCLASS)\nu.mem_map(0x08000000,0x10000)\nprint('ok')",
}
for name, code in CASES.items():
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    print(f"{name}: rc={r.returncode} out={r.stdout.strip()!r} err={r.stderr.strip()[-200:]!r}", flush=True)
