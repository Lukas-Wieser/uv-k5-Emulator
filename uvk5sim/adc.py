from .machine import Peripheral


class SarAdc(Peripheral):
    """SARADC: conversions complete instantly; channel n: STAT at 0x10+8n, DATA at +4."""
    base = 0x400BA000
    size = 0x800

    def __init__(self):
        self.values = {4: 2100, 9: 0}   # ch4 battery voltage, ch9 battery current (raw counts)

    def read(self, off, size):
        if 0x10 <= off < 0x10 + 8 * 16:
            ch, f = divmod(off - 0x10, 8)
            return 1 if f == 0 else self.values.get(ch, 0)
        return None
