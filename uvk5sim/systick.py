from .machine import Peripheral, CPU_HZ


class SysTick(Peripheral):
    base = 0xE000E010
    size = 0x10

    def __init__(self, machine):
        self.m = machine
        self.ctrl = 0
        self.load = 0
        self.start = 0           # cycle count at last reload
        self.fired = 0
        self.streak = 0          # consecutive VAL reads with no other MMIO in between (a delay loop)
        self.last_seq = -1

    def now(self):
        return self.m.cycles

    def read(self, off, size):
        if off == 0x0:
            return self.ctrl
        if off == 0x4:
            self.m.delay_load_read()
            return self.load
        if off == 0x8:
            # reading time advances it a little, so busy-wait loops terminate. Long delay loops
            # (EEPROM write cycles of 8 ms) are stepped 16x faster: far fewer slow Python callbacks.
            seq = self.m.mmio_seq
            self.streak = self.streak + 1 if seq == self.last_seq + 1 else 0
            self.last_seq = seq
            self.m.cycles += 48 * (16 if self.streak >= 64 else 1)
            period = self.load + 1
            return self.load - ((self.now() - self.start) % period)
        if off == 0xC:
            self.m.delay_calib_read()     # patched delay loop (see Machine._check_delay)
            return 0
        return None

    def write(self, off, size, val):
        if off == 0x0:
            self.ctrl = val & 7
            return True
        if off == 0x4:
            self.load = val & 0xFFFFFF
            return True
        if off == 0x8:
            self.start = self.now()
            return True
        return False

    def poll(self):
        """Raise the SysTick exception for each elapsed period."""
        if not (self.ctrl & 1):
            return
        period = self.load + 1
        n = (self.now() - self.start) // period
        if n > self.fired:
            self.fired = n
            if self.ctrl & 2:
                self.m.raise_exc(15)

    def cycles_to_event(self):
        if not (self.ctrl & 1) or not (self.ctrl & 2):
            return 1 << 30
        period = self.load + 1
        return period - ((self.now() - self.start) % period)
