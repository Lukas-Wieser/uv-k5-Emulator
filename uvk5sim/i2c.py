"""Bit-banged I2C bus on GPIOA pin 10 (SCL) / 11 (SDA) with slave devices."""

SCL, SDA = 10, 11


class I2CBus:
    def __init__(self, gpioa):
        self.gpio = gpioa
        self.devs = {}           # 7-bit address -> device
        self.slave_sda = 1       # 0 = a slave pulls SDA low
        self.state = "idle"
        self.bits = 0
        self.nbits = 0
        self.cur = None
        self.rw = 0
        self.out = None
        gpioa.ext[SDA] = lambda: self.slave_sda
        gpioa.listeners.append(self._changed)

    def attach(self, addr7, dev):
        self.devs[addr7] = dev

    def _changed(self, bank, old, new):
        scl0, scl1 = old >> SCL & 1, new >> SCL & 1
        sda0, sda1 = old >> SDA & 1, new >> SDA & 1
        if scl1 and scl0 and sda0 != sda1:       # SDA moved while SCL high
            if sda0 and not sda1:
                self._start()
            else:
                self._stop()
            return
        if scl1 and not scl0:
            self._rise(sda1)
        elif scl0 and not scl1:
            self._fall()

    def _start(self):
        self.state, self.bits, self.nbits = "addr", 0, 0
        self.slave_sda = 1
        if self.cur:
            self.cur.start()

    def _stop(self):
        if self.cur:
            self.cur.stop()
        self.state, self.cur, self.slave_sda = "idle", None, 1

    def _rise(self, sda):
        if self.state in ("addr", "wdata"):
            if self.nbits < 8:
                self.bits = (self.bits << 1) | sda
                self.nbits += 1
        elif self.state == "ack_in":      # master ack after our read byte
            self.master_ack = (sda == 0)

    def _fall(self):
        st = self.state
        if st in ("addr", "wdata") and self.nbits == 8:
            b, self.bits, self.nbits = self.bits, 0, 0
            if st == "addr":
                self.cur = self.devs.get(b >> 1)
                self.rw = b & 1
                ok = self.cur is not None
                if ok:
                    self.cur.start()      # a new transfer begins: the device resets its byte counter
            else:
                ok = self.cur.write(b)
            self.slave_sda = 0 if ok else 1       # ACK
            self.state = "ack_out_r" if (st == "addr" and self.rw) else "ack_out_w"
            if st == "wdata" and ok and getattr(self.cur, "want_read", False):
                self.state = "ack_out_r"
        elif st == "ack_out_w":
            self.slave_sda, self.state = 1, "wdata"
        elif st == "ack_out_r":
            self._load_byte()
        elif st == "rdata":
            self.nbits += 1
            if self.nbits == 8:
                self.slave_sda, self.state = 1, "ack_in"
            else:
                self.slave_sda = self.out >> (7 - self.nbits) & 1
        elif st == "ack_in":
            if self.master_ack:
                self._load_byte()
            else:
                self.slave_sda, self.state = 1, "idle"

    def _load_byte(self):
        self.out = self.cur.read()
        self.nbits = 0
        self.slave_sda = self.out >> 7 & 1
        self.state = "rdata"


class Eeprom24:
    """24C64-style EEPROM, 16-bit address, auto-increment."""
    def __init__(self, size=0x2000, data=None):
        self.mem = bytearray(data or b"\xff" * size)
        self.size = len(self.mem)
        self.ptr = 0
        self.nb = 0
        self.dirty = False

    def start(self):
        self.nb = 0

    def stop(self):
        pass

    def write(self, b):
        if self.nb == 0:
            self.ptr = (self.ptr & 0xFF) | b << 8
        elif self.nb == 1:
            self.ptr = (self.ptr & 0xFF00) | b
        else:
            self.mem[self.ptr % self.size] = b
            self.ptr += 1
            self.dirty = True
        self.nb += 1
        self.ptr %= self.size
        return True

    def read(self):
        b = self.mem[self.ptr % self.size]
        self.ptr = (self.ptr + 1) % self.size
        return b


class Bk1080Stub:
    """BK1080 FM chip. Frame: 0x80, (reg<<1 | rw), then 16-bit data, big-endian."""
    def __init__(self):
        self.regs = [0] * 128
        self.regs[1] = 0x1080            # chip id
        self.want_read = False
        self.nb, self.hi, self.rbyte, self.ptr = 0, None, 0, 0

    def start(self):
        self.nb = 0
        self.hi = None
        self.want_read = False
        self.rbyte = 0

    def stop(self):
        pass

    def write(self, b):
        if self.nb == 0:
            self.ptr = b >> 1 & 0x7F
            self.want_read = bool(b & 1)
        elif self.hi is None:
            self.hi = b
        else:
            self.regs[self.ptr % 128] = self.hi << 8 | b
            self.ptr += 1
            self.hi = None
        self.nb += 1
        return True

    def read(self):
        v = self.regs[self.ptr % 128]
        b = v >> 8 & 0xFF if self.rbyte == 0 else v & 0xFF
        self.rbyte ^= 1
        if self.rbyte == 0:
            self.ptr += 1
        return b
