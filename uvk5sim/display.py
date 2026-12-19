"""SPI0 master + ST7565 128x64 panel (page format, LSB at the top)."""
from .machine import Peripheral

A0_PIN, RES_PIN = 9, 11     # GPIOB


class Spi(Peripheral):
    size = 0x800

    def __init__(self, base, on_byte):
        self.base = base
        self.on_byte = on_byte
        self.regs = {}

    def read(self, off, size):
        if off == 0x14:      # IF: undocumented bit 5 = tx busy -> never busy
            return 0
        if off == 0x18:      # FIFOST: TX fifo never full
            return 0
        return None

    def write(self, off, size, val):
        if off == 4:         # WDR
            self.on_byte(val & 0xFF)
            return True
        return False


class St7565:
    W, H, PAGES, COL_OFFSET = 128, 64, 8, 4

    def __init__(self, gpiob, display_cols=132):
        self.gpiob = gpiob
        self.ram = [[0] * display_cols for _ in range(self.PAGES)]
        self.page = self.col = 0
        self.on = False
        self.contrast = 0
        self.start_line = 0
        self.set_ev = False
        self.blits = 0

    def spi_byte(self, b):
        if self.gpiob.level(A0_PIN):                   # data
            if self.col < len(self.ram[0]):
                self.ram[self.page][self.col] = b
            self.col += 1
            if self.col == len(self.ram[0]) :
                self.blits += 0
            return
        if self.set_ev:
            self.contrast, self.set_ev = b & 0x3F, False
        elif 0xB0 <= b <= 0xB7:
            self.page = b & 7
        elif b & 0xF0 == 0x10:
            self.col = (self.col & 0x0F) | (b & 0x0F) << 4
        elif b & 0xF0 == 0x00:
            self.col = (self.col & 0xF0) | (b & 0x0F)
        elif b == 0x81:
            self.set_ev = True
        elif b & 0xC0 == 0x40:
            self.start_line = b & 0x3F
        elif b & 0xFE == 0xAE:
            self.on = bool(b & 1)

    def pixels(self):
        """128x64 list of rows, 1 = pixel on."""
        rows = []
        for y in range(self.H):
            r = (y + self.start_line) % self.H
            page, bit = r >> 3, r & 7
            rows.append([self.ram[page][x + self.COL_OFFSET] >> bit & 1 for x in range(self.W)])
        return rows

    def save_png(self, path, scale=4, fg=(10, 20, 40), bg=(155, 190, 70), border=1):
        from PIL import Image
        img = Image.new("RGB", (self.W + 2 * border, self.H + 2 * border), bg)
        if self.on:
            px = img.load()
            for y, row in enumerate(self.pixels()):
                for x, v in enumerate(row):
                    if v:
                        px[x + border, y + border] = fg
        img.resize((img.width * scale, img.height * scale), Image.NEAREST).save(path)
