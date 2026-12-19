from .machine import Peripheral


class GpioBank(Peripheral):
    """DP32G030 GPIO bank: DATA at +0, DIR at +4 (1 = output).

    Reading DATA returns the output latch for output pins and the externally
    driven level for input pins. `ext` maps pin -> callable returning 0/1.
    `listeners` are called as f(bank, old_level_vector, new_level_vector)
    whenever the pin levels seen from outside change.
    """
    size = 0x800

    def __init__(self, base, name):
        self.base = base
        self.name = name
        self.data = 0
        self.dir = 0
        self.ext = {}
        self.pullup = 0xFFFF   # unconnected input pins float high
        self.listeners = []

    def level(self, pin):
        if self.dir >> pin & 1:
            return self.data >> pin & 1
        f = self.ext.get(pin)
        return f() if f else (self.pullup >> pin & 1)

    def levels(self):
        d = self.dir
        v = (self.data & d) | (self.pullup & ~d & 0xFFFF)
        for pin, f in self.ext.items():
            if not d >> pin & 1:
                v = (v & ~(1 << pin)) | (f() & 1) << pin
        return v

    def read(self, off, size):
        if off == 0:
            return self.levels()
        if off == 4:
            return self.dir
        return None

    def write(self, off, size, val):
        if off not in (0, 4):
            return False
        old = self.levels()
        if off == 0:
            self.data = val & 0xFFFF
        else:
            self.dir = val & 0xFFFF
        new = self.levels()
        if old != new:
            for f in self.listeners:
                f(self, old, new)
        return True
