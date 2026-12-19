"""Wires machine, peripherals and external chips of a UV-K5 together."""
from .machine import Machine
from .systick import SysTick
from .gpio import GpioBank
from .i2c import I2CBus, Eeprom24, Bk1080Stub
from .display import Spi, St7565
from .bk4819 import Bk4819
from .adc import SarAdc
from .keypad import Keypad


class Radio:
    def __init__(self, firmware: bytes, eeprom: bytes | None = None, log=None):
        self.m = m = Machine(firmware, log=log)
        m.add(SysTick(m))
        self.gpioa = GpioBank(0x40060000, "A")
        self.gpiob = GpioBank(0x40060800, "B")
        self.gpioc = GpioBank(0x40061000, "C")
        for g in (self.gpioa, self.gpiob, self.gpioc):
            m.add(g)
        self.i2c = I2CBus(self.gpioa)
        self.eeprom = Eeprom24(data=bytearray(eeprom) if eeprom else None)
        self.i2c.attach(0x50, self.eeprom)
        self.bk1080 = Bk1080Stub()
        self.i2c.attach(0x40, self.bk1080)
        self.lcd = St7565(self.gpiob)
        m.add(Spi(0x400B8000, self.lcd.spi_byte))
        self.bk4819 = Bk4819(self.gpioc)
        self.keypad = Keypad(self.gpioa, self.gpioc)
        self.adc = SarAdc()
        m.add(self.adc)

    def run_cycles(self, n, slice_=1000):
        end = self.m.cycles + n
        while self.m.cycles < end:
            self.m.step(slice_)

    def run_ms(self, ms):
        self.run_cycles(ms * 48_000)

    def screenshot(self, path, **kw):
        self.lcd.save_png(path, **kw)

    def tap(self, key, hold_ms=100, gap_ms=150):
        self.keypad.press(key)
        self.run_ms(hold_ms)
        self.keypad.release(key)
        self.run_ms(gap_ms)
