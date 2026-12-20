"""Cortex-M0 machine (DP32G030) on top of Unicorn.

Time model: 1 instruction = 1 cycle at 48 MHz. The CPU runs in small slices,
between slices pending exceptions are injected by hand (Unicorn has no NVIC
for M0).
"""
import ctypes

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
        try:    # default is a 1 GB code cache per instance; 60 KB of firmware needs a fraction of it
            self.uc.ctl_set_tcg_buffer_size(32 << 20)
        except Exception:
            pass
        self.cycles = 0
        self.mmio_seq = 0                       # counts MMIO accesses (lets SysTick detect pure delay loops)
        self.periphs: list[Peripheral] = []
        self.regs_shadow: dict[int, int] = {}   # unknown registers just store
        self.unknown: dict[int, int] = {}       # addr -> access count (for logging)
        self.pending: list[int] = []            # exception numbers
        self.in_irq = 0
        self.reset_requested = False            # firmware asked for a system reset (AIRCR.SYSRESETREQ)
        self.log = log or (lambda *a: None)
        self.delay_seen = set()                 # PCs of SysTick LOAD reads already checked for a delay loop
        self.delay_new = []                     # candidates to check after the current slice
        self.delay_hle = {}                     # pc of a patched delay loop -> register holding its ticks
        self.delay_treg = None                  # that register, if all patched loops use the same one
        try:        # direct register read: the binding's reg_read is several times slower (hot path)
            from unicorn.unicorn_py3.unicorn import uclib
            buf, uch = ctypes.c_uint32(), self.uc._uch

            def reg(r, f=uclib.uc_reg_read, b=ctypes.byref(buf), buf=buf):
                f(uch, r, b)
                return buf.value
            self.reg = reg
        except Exception:
            self.reg = self.uc.reg_read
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

    def close(self):
        """Free the Unicorn instance now. The MMIO callbacks form a reference cycle, so without this
        every reloaded firmware keeps its emulator (and its code cache) until the garbage collector runs."""
        fin = getattr(self.uc, "_Uc__finalizer", None)
        if fin is not None:
            fin()

    # -- bus ---------------------------------------------------------
    def add(self, p: Peripheral):
        self.periphs.append(p)
        self._where = {}       # address -> peripheral cache

    def _find(self, addr):
        try:
            return self._where[addr]
        except KeyError:
            pass
        except AttributeError:
            self._where = {}
        found = None
        for p in self.periphs:
            if p.base <= addr < p.base + p.size:
                found = p
                break
        self._where[addr] = found
        return found

    def _bus_read(self, addr, size):
        self.mmio_seq += 1
        p = self._find(addr)
        if p:
            v = p.read(addr - p.base, size)
            if v is not None:
                return v
        self.unknown[addr] = self.unknown.get(addr, 0) + 1
        return self.regs_shadow.get(addr, 0)

    AIRCR = 0xE000ED0C

    def _bus_write(self, addr, size, val):
        self.mmio_seq += 1
        if addr == self.AIRCR and val >> 16 == 0x05FA and val & 4:     # NVIC_SystemReset()
            self.reset_requested = True
            self.uc.emu_stop()
            return
        p = self._find(addr)
        if p and p.write(addr - p.base, size, val):
            return
        self.regs_shadow[addr] = val
        self.log(f"W {addr:08X} <= {val:X}")

    # -- fast busy-wait delays ----------------------------------------
    def note_delay_candidate(self, pc):
        """SysTick LOAD was read at pc: maybe the start of a SYSTICK_DelayUs busy-wait loop."""
        if pc not in self.delay_seen:
            self.delay_seen.add(pc)
            self.delay_new.append(pc)

    def _thumb(self, a):
        return int.from_bytes(self.uc.mem_read(a, 2), "little")

    def _check_delay(self, pc):
        """Recognise the DualTachyon SYSTICK_DelayUs loop (used by stock and derived firmware):

            ldr  rL, [rB, #4]        ; SysTick->LOAD          <- pc
            ldr  rP, [rB, #8]        ; SysTick->VAL
            ldr  rC, [rB, #8]        ; inner loop: wait until VAL changes
            ...
            cmp  rT, rE ; bhi ...    ; while (elapsed < ticks)
            pop  {..., pc}

        Each microsecond of delay costs three slow MMIO callbacks, and the I2C bit-bang calls it for
        every clock edge. So the LOAD read is patched into a read of CALIB (+0xC), which advances
        time by `ticks` cycles (see delay_calib_read), and the next instruction into a branch to the
        pop: one callback per delay. Anything that doesn't match exactly is left alone."""
        try:
            i0, i1, i2 = self._thumb(pc), self._thumb(pc + 2), self._thumb(pc + 4)
        except UcError:
            return
        # LDR Rt,[Rn,#imm]: 0110 1 imm5 Rn Rt
        def ldr(i, imm):
            return (i & 0xF800) == 0x6800 and (i >> 6 & 31) == imm // 4
        if not (ldr(i0, 4) and ldr(i1, 8) and ldr(i2, 8)):
            return
        base = i0 >> 3 & 7
        if (i1 >> 3 & 7) != base or (i2 >> 3 & 7) != base:
            return
        for a in range(pc + 6, pc + 48, 2):
            i = self._thumb(a)
            if (i & 0xFF00) == 0xBD00:                      # pop {..., pc}
                cmp, bhi = self._thumb(a - 4), self._thumb(a - 2)
                if (cmp & 0xFFC0) == 0x4280 and (bhi & 0xFF00) == 0xD800:
                    off = a - (pc + 2 + 4)                   # B <pop> right after the LOAD read
                    if not -2048 <= off < 2048:
                        return
                    ld = (i0 & ~(31 << 6)) | (3 << 6)       # LOAD (#4) -> CALIB (#12): "delay" register
                    self.uc.mem_write(pc, ld.to_bytes(2, "little")
                                      + (0xE000 | (off >> 1 & 0x7FF)).to_bytes(2, "little"))
                    self.uc.ctl_flush_tb()      # drop code translated before the patch
                    self.delay_hle[pc] = self._TREG[cmp & 7]  # cmp Rn(=ticks), Rm(=elapsed)
                    regs = set(self.delay_hle.values())
                    self.delay_treg = regs.pop() if len(regs) == 1 else None
                return
            if (i & 0xFF00) == 0xBC00 or i == 0x4770:      # other function epilogue: give up
                return

    _TREG = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
             UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7)

    def delay_load_read(self):
        """SysTick LOAD read: remember where, to look for a delay loop after this slice."""
        if len(self.delay_seen) < 32:
            self.note_delay_candidate(self.reg(UC_ARM_REG_PC))

    def delay_calib_read(self):
        """SysTick CALIB read: in a patched delay loop this stands for the whole delay."""
        treg = self.delay_treg
        if treg is None:
            treg = self.delay_hle.get(self.reg(UC_ARM_REG_PC))
            if treg is None:
                return
        self.cycles += self.reg(treg)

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
        while self.delay_new:
            self._check_delay(self.delay_new.pop())
        if self._at_wfi():
            # CPU sleeps: jump straight to the next event instead of burning slices
            n = max(1, min([p.cycles_to_event() for p in self.periphs
                            if hasattr(p, "cycles_to_event")] + [self.max_idle]))
        self.cycles += n
        for p in self.periphs:
            if hasattr(p, 'poll'):
                p.poll()
        return n
