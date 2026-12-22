"""BK4819 transceiver, 3-wire serial on GPIOC: SCN=0, SCL=1, SDA=2."""

SCN, SCL, SDA = 0, 1, 2


class Bk4819:
    def __init__(self, gpioc):
        self.g = gpioc
        self.regs = {}
        self.read_hooks = {}      # reg -> callable() -> value
        self.write_hooks = {}     # reg -> callable(value)
        self.sel = False
        self.nclk = 0
        self.cmd = 0
        self.wval = 0
        self.rval = 0
        self.slave_bit = 1
        self.log = None
        # simulated radio environment
        self.noise_dbm = -120
        self.signals = {}         # frequency in 10 Hz units -> dBm; missing = noise floor
        self.rssi_override = None # dBm, wins over `signals` when set
        self.flags = 0            # REG_02 interrupt flags
        self.tone_code = 0        # REG_0B[11:8]
        self.rx_tone_hz = 0       # tone of the received signal (Hz, or a pair for a double tone), 0 = none
        self.read_hooks[0x67] = self._rssi_reg
        self.read_hooks[0x02] = lambda: self.flags
        self.read_hooks[0x0C] = lambda: 1 if self.flags else 0
        self.read_hooks[0x0B] = lambda: self.tone_code << 8
        self.write_hooks[0x02] = lambda v: setattr(self, "flags", 0)
        gpioc.ext[SDA] = lambda: self.slave_bit
        gpioc.listeners.append(self._changed)

    FLAG_5TONE = 1 << 11
    FLAG_SQUELCH_FOUND = 1 << 3

    @property
    def frequency(self):
        return (self.regs.get(0x39, 0) << 16 | self.regs.get(0x38, 0))

    def rssi_dbm(self):
        if self.rssi_override is not None:
            return self.rssi_override
        return self.signals.get(self.frequency, self.noise_dbm)

    def _rssi_reg(self):
        return max(0, min(0x1FF, int((self.rssi_dbm() + 160) * 2)))

    AF_FM, AF_BEEP = 1, 3

    def audio_out(self):
        """What the chip puts on its AF output: (frequency in Hz, linear level 0..1) or None.
        A received double tone gives a pair of frequencies.

        Tone generator: REG_47 AF = BEEP, REG_70 tone 1 enabled, frequency in REG_71
        (f * 10.32444), level from the tone 1 gain (firmware: 96 = full pager volume).
        Receiver: REG_47 AF = FM while a simulated 5-tone signal is on air, level from the
        AF Rx gain 2 in REG_48[9:4] (0.5 dB per step, firmware: 58 = full volume)."""
        af = self.regs.get(0x47, 0) >> 8 & 0xF
        if af == self.AF_BEEP:
            r70 = self.regs.get(0x70, 0)
            if not r70 >> 15 & 1:
                return None
            f = self.regs.get(0x71, 0) / 10.32444
            return (round(f), min(1.0, (r70 >> 8 & 0x7F) / 96)) if 20 < f < 20000 else None
        if af == self.AF_FM and self.rx_tone_hz:
            g = self.regs.get(0x48, 0) >> 4 & 0x3F
            return self.rx_tone_hz, min(1.0, 10 ** ((g - 58) * 0.5 / 20))
        return None

    def emit_5tone(self, index):
        """Report a decoded SelCall symbol (BK4819 index 0..10, see zvei.c)."""
        self.tone_code = index
        self.flags |= self.FLAG_5TONE

    def reg(self, r):
        if r in self.read_hooks:
            return self.read_hooks[r]() & 0xFFFF
        return self.regs.get(r, 0)

    def _changed(self, bank, old, new):
        sel0, sel1 = old >> SCN & 1, new >> SCN & 1
        if sel0 and not sel1:                       # select
            self.sel, self.nclk, self.cmd, self.slave_bit = True, 0, 0, 1
            return
        if sel1 and not sel0:
            self.sel, self.slave_bit = False, 1
            return
        if not self.sel:
            return
        scl0, scl1 = old >> SCL & 1, new >> SCL & 1
        if scl1 and not scl0:                       # rising edge: sample
            sda = new >> SDA & 1
            n = self.nclk
            if n < 8:
                self.cmd = self.cmd << 1 | sda
            elif not self.cmd & 0x80:
                self.wval = self.wval << 1 | sda
            self.nclk += 1
            if self.nclk == 24 and not self.cmd & 0x80:
                r = self.cmd & 0x7F
                self.regs[r] = self.wval & 0xFFFF
                if r in self.write_hooks:
                    self.write_hooks[r](self.wval & 0xFFFF)
                self.wval = 0
            if self.nclk == 8 and self.cmd & 0x80:
                self.rval = self.reg(self.cmd & 0x7F)
        elif scl0 and not scl1:                     # falling edge: next read bit
            if self.cmd & 0x80 and self.nclk >= 8:
                k = self.nclk - 8
                self.slave_bit = self.rval >> (15 - k) & 1 if k < 16 else 1
        # present first read bit as soon as the command byte is complete
        if self.cmd & 0x80 and self.nclk == 8:
            self.slave_bit = self.rval >> 15 & 1
