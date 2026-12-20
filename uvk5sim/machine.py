"""Cortex-M0 machine (DP32G030) on top of Unicorn.

Time model: 1 instruction = 1 cycle at 48 MHz. The CPU runs in small slices,
between slices pending exceptions are injected by hand (Unicorn has no NVIC
for M0).
"""
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_MEM_UNMAPPED, UcError
from unicorn.arm_const import *

CPU_HZ = 48_000_000
FLASH_BASE, FLASH_SIZE = 0x00000000, 0x10000   # 64 KB window (60 KB used)
SRAM_BASE, SRAM_SIZE = 0x20000000, 0x4000
PERIPH_BASE, PERIPH_SIZE = 0x40000000, 0x100000
SCS_BASE, SCS_SIZE = 0xE000E000, 0x1000
EXC_RETURN = 0xFFFFFFF9


class Peripheral:
    """Register block; subclasses override read/write for offsets they know."""
    base = 0
    size = 0x1000

    def read(self, off, size):
        return None   # None = unknown, handled by the bus

    def write(self, off, size, val):
        return False  # False = unknown


class Machine:
    def __init__(self, firmware: bytes, log=None):
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        self.cycles = 0
        self.mmio_seq = 0                       # counts MMIO accesses (lets SysTick detect pure delay loops)
        self.periphs: list[Peripheral] = []
        self.regs_shadow: dict[int, int] = {}   # unknown registers just store
        self.unknown: dict[int, int] = {}       # addr -> access count (for logging)
        self.pending: list[int] = []            # exception numbers
        self.in_irq = 0
        self.log = log or (lambda *a: None)
        uc = self.uc
        uc.mem_map(FLASH_BASE, FLASH_SIZE)
        uc.mem_write(FLASH_BASE, firmware)
        uc.mem_map(SRAM_BASE, SRAM_SIZE)
        for base, size in ((PERIPH_BASE, PERIPH_SIZE), (SCS_BASE, SCS_SIZE)):
            uc.mmio_map(base, size,
                        lambda u, off, sz, ud, b=base: self._bus_read(b + off, sz), None,
                        lambda u, off, sz, val, ud, b=base: self._bus_write(b + off, sz, val), None)
        uc.mem_map(0xFFFF0000, 0x1000)   # EXC_RETURN fetch target
        sp = int.from_bytes(firmware[0:4], "little")
        pc = int.from_bytes(firmware[4:8], "little")
        uc.reg_write(UC_ARM_REG_SP, sp)
        self.vtor = 0
        self.pc = pc & ~1

    # -- bus ---------------------------------------------------------
    def add(self, p: Peripheral):
        self.periphs.append(p)

    def _find(self, addr):
        for p in self.periphs:
            if p.base <= addr < p.base + p.size:
                return p
        return None

    def _bus_read(self, addr, size):
        self.mmio_seq += 1
        p = self._find(addr)
        if p:
            v = p.read(addr - p.base, size)
            if v is not None:
                return v
        self.unknown[addr] = self.unknown.get(addr, 0) + 1
        return self.regs_shadow.get(addr, 0)

    def _bus_write(self, addr, size, val):
        self.mmio_seq += 1
        p = self._find(addr)
        if p and p.write(addr - p.base, size, val):
            return
        self.regs_shadow[addr] = val
        self.log(f"W {addr:08X} <= {val:X}")

    # -- execution ---------------------------------------------------
    def raise_exc(self, n):
        if n not in self.pending:
            self.pending.append(n)

    def _enter(self, n):
        uc = self.uc
        sp = uc.reg_read(UC_ARM_REG_SP) - 32
        frame = [uc.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                                          UC_ARM_REG_R3, UC_ARM_REG_R12, UC_ARM_REG_LR)]
        frame.append(self.pc | 0)
        frame.append(uc.reg_read(UC_ARM_REG_XPSR) | (1 << 24))
        uc.mem_write(sp, b"".join(v.to_bytes(4, "little") for v in frame))
        uc.reg_write(UC_ARM_REG_SP, sp)
        uc.reg_write(UC_ARM_REG_LR, EXC_RETURN)
        handler = int.from_bytes(uc.mem_read(self.vtor + 4 * n, 4), "little")
        self.pc = handler & ~1
        self.in_irq += 1

    def _leave(self):
        uc = self.uc
        sp = uc.reg_read(UC_ARM_REG_SP)
        fr = [int.from_bytes(uc.mem_read(sp + 4 * i, 4), "little") for i in range(8)]
        for r, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                         UC_ARM_REG_R12, UC_ARM_REG_LR), fr[:6]):
            uc.reg_write(r, v)
        uc.reg_write(UC_ARM_REG_SP, sp + 32)
        self.pc = fr[6] & ~1
        uc.reg_write(UC_ARM_REG_XPSR, fr[7] & ~(1 << 24))
        self.in_irq -= 1

    max_idle = 48_000          # at most 1 ms per idle jump, so scripted input stays timely

    def _at_wfi(self):
        # Unicorn halts on WFI with PC after the instruction
        return bytes(self.uc.mem_read(self.pc - 2, 2)) == b"\x30\xbf" if self.pc >= 2 else False

    def step(self, n=1000):
        """Run up to n instructions, then service one pending exception."""
        uc = self.uc
        if self.pending and self.in_irq == 0:
            self._enter(self.pending.pop(0))
        try:
            uc.emu_start(self.pc | 1, EXC_RETURN & ~1 | 0, count=n)
        except UcError as e:
            pc = uc.reg_read(UC_ARM_REG_PC)
            if pc >= 0xFFFF0000 or pc == (EXC_RETURN & ~1):
                self._leave()
                return n
            raise
        self.pc = uc.reg_read(UC_ARM_REG_PC)
        if self._at_wfi():
            # CPU sleeps: jump straight to the next event instead of burning slices
            n = max(1, min([p.cycles_to_event() for p in self.periphs
                            if hasattr(p, "cycles_to_event")] + [self.max_idle]))
        self.cycles += n
        for p in self.periphs:
            if hasattr(p, 'poll'):
                p.poll()
        return n
