"""Wires machine, peripherals and external chips of a UV-K5 together."""
from .machine import Machine
from .systick import SysTick
from .gpio import GpioBank
from .i2c import I2CBus, Eeprom24, Bk1080Stub
from .display import Spi, St7565
from .bk4819 import Bk4819
from .adc import SarAdc
from .keypad import Keypad
from .uart import Dma, Uart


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
        self._default_calibration()
        self.i2c.attach(0x50, self.eeprom)
        self.bk1080 = Bk1080Stub()
        self.i2c.attach(0x40, self.bk1080)
        self.lcd = St7565(self.gpiob)
        m.add(Spi(0x400B8000, self.lcd.spi_byte))
        self.bk4819 = Bk4819(self.gpioc)
        self.audio_log = None   # set to a deque to record the speaker output every 10 ms (live view)
        self.audio_next = 0
        self.keypad = Keypad(self.gpioa, self.gpioc)
        self.adc = SarAdc()
        m.add(self.adc)
        self.dma = Dma()
        self.uart = Uart(m, self.dma)
        m.add(self.dma)
        m.add(self.uart)

    CAL_BATTERY = 0x1F40        # 6 x uint16: ADC counts at the battery voltage steps (stock layout)
    CAL_BATTERY_DEFAULT = (1900, 2000, 1900, 1900, 1900, 2300)

    def _default_calibration(self):
        """A real radio always carries factory calibration. A blank EEPROM (all 0xFF) has none, and
        firmwares like F4HWN/egzumer then read an absurd battery voltage (counts * 760 / 0xFFFF),
        treat the battery as empty and power-save at boot without ever drawing a screen. Fill in values
        that make the simulated ADC (2100 counts) read 8.4 V."""
        a = self.CAL_BATTERY
        mem = self.eeprom.mem
        if all(b == 0xFF for b in mem[a:a + 12]):
            for i, v in enumerate(self.CAL_BATTERY_DEFAULT):
                mem[a + 2 * i:a + 2 * i + 2] = v.to_bytes(2, "little")

    AUDIO_STEP = 480_000    # speaker output is sampled every 10 ms (the firmware's audio tick)

    def run_cycles(self, n, slice_=1000):
        end = self.m.cycles + n
        while self.m.cycles < end:
            self.uart.tick()
            self.m.step(slice_)
            if self.audio_log is not None and self.m.cycles >= self.audio_next:
                self.audio_next = self.m.cycles + self.AUDIO_STEP
                self.audio_log.append(self.audio_out())

    def run_ms(self, ms):
        self.run_cycles(ms * 48_000)

    def screenshot(self, path, **kw):
        self.lcd.save_png(path, **kw)

    def tap(self, key, hold_ms=100, gap_ms=150):
        self.keypad.press(key)
        self.run_ms(hold_ms)
        self.keypad.release(key)
        self.run_ms(gap_ms)

    ZVEI_INDEX = {**{str(d): d - 1 for d in range(1, 10)}, "0": 9, "R": 10, "r": 10}
    # ZVEI-1 tone frequencies by BK4819 index (1..9, 0, R)
    ZVEI_HZ = [1060, 1160, 1270, 1400, 1530, 1670, 1830, 2000, 2200, 2400, 2600]
    AUDIO_AMP_PIN = 4       # GPIOC4: speaker amplifier enable

    def audio_out(self):
        """Speaker output: (frequency Hz, level 0..1) or None while the amplifier is off or silent."""
        if not self.gpioc.level(self.AUDIO_AMP_PIN):
            return None
        return self.bk4819.audio_out()

    ZVEI_PAUSE_MS = 600     # "P": pause between two sequences, as between the two IDs of a double call

    # ZVEI double tones for siren control (Austrian assignment), sent after the 5-tone sequence
    ZVEI_FUNCTIONS = {
        "feuer": (675, 1240),           # Feueralarm
        "probe": (675, 1860),           # Probealarm
        "zivilalarm": (675, 825),       # Zivilschutzalarm
        "warnung": (675, 2280),         # Zivilschutzwarnung
        "entwarnung": (675, 1010),      # Zivilschutzentwarnung
    }
    ZVEI_DOUBLE_MS = 5000       # length of the double tone on air

    def send_zvei(self, digits, dbm=-70, freq=None, function=None, tone_ms=70, tail_ms=700):
        """Play a 5-tone sequence as the BK4819 would decode it, running the emulation meanwhile."""
        for ms in self.zvei_steps(digits, dbm, freq, function, tone_ms, tail_ms):
            self.run_ms(ms)

    def zvei_steps(self, digits, dbm=-70, freq=None, function=None, tone_ms=70, tail_ms=700):
        """Generator behind send_zvei: changes the received signal and yields how many milliseconds
        to run until the next change. A digit equal to its predecessor is sent as R (ZVEI rule),
        like the real generator does. P is a pause without tone (the carrier stays on); P several
        times makes it longer. `function` adds a double tone from ZVEI_FUNCTIONS; it is only heard,
        the chip's 5-tone decoder reports nothing for it."""
        digits = digits.upper()
        bad = set(digits) - set(self.ZVEI_INDEX) - {"P"}
        if bad:
            raise ValueError("5-tone: only 0-9, R and P allowed, not " + "".join(sorted(bad)))
        if function and function not in self.ZVEI_FUNCTIONS:
            raise ValueError("unknown ZVEI function " + function)
        return self._zvei_steps(digits, dbm, freq, function, tone_ms, tail_ms)

    def _zvei_steps(self, digits, dbm, freq, function, tone_ms, tail_ms):
        rf = self.bk4819
        old = rf.rssi_override
        if freq is not None:
            rf.signals[freq] = dbm
        else:
            rf.rssi_override = dbm
        try:
            prev = None
            for ch in digits:
                if ch == "P":
                    rf.rx_tone_hz = 0
                    yield self.ZVEI_PAUSE_MS
                    prev = None
                    continue
                sent = "R" if ch == prev else ch
                rf.emit_5tone(self.ZVEI_INDEX[sent])
                rf.rx_tone_hz = self.ZVEI_HZ[self.ZVEI_INDEX[sent]]
                yield tone_ms // 2
                rf.emit_5tone(self.ZVEI_INDEX[sent])   # the chip reports a long tone repeatedly
                yield tone_ms - tone_ms // 2
                prev = sent
            rf.rx_tone_hz = 0
            if function:
                yield self.ZVEI_PAUSE_MS
                rf.rx_tone_hz = self.ZVEI_FUNCTIONS[function]
                yield self.ZVEI_DOUBLE_MS
        finally:
            rf.rx_tone_hz = 0
            if freq is not None:
                rf.signals.pop(freq, None)
            else:
                rf.rssi_override = old
        yield tail_ms
