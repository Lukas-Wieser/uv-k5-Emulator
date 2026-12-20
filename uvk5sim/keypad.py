"""4x5 key matrix on GPIOA (columns = inputs A3..A6, rows = outputs A10..A13) plus PTT on C5."""

# key name -> (row, column pin); row 0 = no row line (side keys, always pulled low)
KEYS = {
    "SIDE1": (0, 3), "SIDE2": (0, 4),
    "MENU": (1, 3), "1": (1, 4), "4": (1, 5), "7": (1, 6),
    "UP": (2, 3), "2": (2, 4), "5": (2, 5), "8": (2, 6),
    "DOWN": (3, 3), "3": (3, 4), "6": (3, 5), "9": (3, 6),
    "EXIT": (4, 3), "STAR": (4, 4), "0": (4, 5), "F": (4, 6),
}
ALIASES = {"*": "STAR", "#": "F", "ESC": "EXIT", "A": "MENU", "B": "UP", "C": "DOWN", "D": "EXIT"}
PTT_PIN = 5


class Keypad:
    def __init__(self, gpioa, gpioc):
        self.a, self.c = gpioa, gpioc
        self.down = set()
        self._sync()

    def _sync(self):
        """Hook the pins into the GPIO banks only while a key is down: with no key pressed the
        pull-ups give the same levels, and GPIOA is read on every I2C clock edge (hot path)."""
        for pin in (3, 4, 5, 6):
            if self.down:
                self.a.ext[pin] = lambda p=pin: self._col(p)
            else:
                self.a.ext.pop(pin, None)
        if self.down:
            self.c.ext[PTT_PIN] = lambda: 0 if "PTT" in self.down else 1
        else:
            self.c.ext.pop(PTT_PIN, None)

    def _row_low(self, row):
        pin = 9 + row
        return bool(self.a.dir >> pin & 1) and not (self.a.data >> pin & 1)

    def _col(self, pin):
        for name in self.down:
            k = KEYS.get(name)
            if k and k[1] == pin and (k[0] == 0 or self._row_low(k[0])):
                return 0
        return 1

    @staticmethod
    def norm(name):
        n = name.upper()
        n = ALIASES.get(n, n)
        if n != "PTT" and n not in KEYS:
            raise ValueError(f"unknown key {name!r}")
        return n

    def press(self, name):
        self.down.add(self.norm(name))
        self._sync()

    def release(self, name):
        self.down.discard(self.norm(name))
        self._sync()
