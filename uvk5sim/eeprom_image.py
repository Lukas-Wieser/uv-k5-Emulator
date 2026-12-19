"""Builds EEPROM images for the Feuerwehr-Pager firmware (layout: see its settings.h / settings_pager.h)."""
import struct

SIZE = 0x2000


def _name_bit_pos(i):
    return 20 + i if i < 4 else 28 + i


class EepromImage:
    def __init__(self):
        self.mem = bytearray(b"\xff" * SIZE)
        self._pager_init()

    # -- channels (CHIRP layout) --------------------------------------
    def channel(self, number, freq_hz, name="", zvei=True, am=False, narrow=False):
        i = number - 1
        rec = bytearray(16)
        rec[0:4] = struct.pack("<I", freq_hz // 10)
        rec[11] = 0x10 if am else 0
        rec[12] = 0x02 if narrow else 0
        self.mem[i * 16:i * 16 + 16] = rec
        self.mem[0x0F50 + i * 16:0x0F50 + i * 16 + 16] = name.encode("ascii")[:16].ljust(16, b"\0")
        self.mem[0x0D60 + i] = 0x00 if zvei else 0x20   # bit 3 = free, bit 5 = ZVEI off

    # -- settings 0x1D00 ----------------------------------------------
    def settings(self, channel=1, dual_watch=0, squelch=3, backlight=200, freq_hz=173_500_000):
        dw = 8 + dual_watch if dual_watch else 0
        self.mem[0x1D00:0x1D10] = struct.pack("<IIBBBBBB2s", 0x314D354B, freq_hz // 10, 0, 0,
                                              dw, squelch, backlight, channel, b"\0\0")

    # -- pager settings 0x1D10 (240 bytes) ----------------------------
    def _pager_init(self):
        p = bytearray(240)
        struct.pack_into("<IBB", p, 0, 0x5041474E, 3, 1)      # magic, version, mode = standard
        p[6:10] = bytes([1, 2, 3, 4])
        p[10] = 0                                           # admin PIN off
        p[11] = 0
        for i in range(16):
            o = 12 + i * 14
            p[o:o + 14] = bytes([0xFF, 0xFF, 0x0F, 3 << 3 | 3, *([0] * 10)])
        p[236], p[237], p[238], p[239] = 1, 1, 0, 0xFF
        self.pager = p

    def mode(self, mode):
        self.pager[5] = mode          # 0 disabled, 1 standard, 2 listening

    def sequence(self, slot, code, name="", alarm_type=3, duration_index=3, active=True):
        """code: five chars 0-9 or R."""
        o = 12 + slot * 14
        seq = bytearray(14)
        nib = [10 if c in "Rr" else int(c) for c in code] + [0x0F] * 0
        for i, v in enumerate(nib):
            seq[i // 2] |= v << (4 * (i % 2))
        seq[3] = (alarm_type & 7) | (duration_index & 7) << 3 | (0x80 if active else 0)
        for ci, c in enumerate(name.upper()[:14].ljust(14)):
            v = max(0, min(63, ord(c) - 32)) if " " <= c <= "_" else 0
            for bit in range(6):
                pos = _name_bit_pos(ci * 6 + bit)
                if v >> bit & 1:
                    seq[pos // 8] |= 1 << (pos % 8)
        self.pager[o:o + 14] = seq

    def to_bytes(self):
        m = bytearray(self.mem)
        m[0x1D10:0x1D10 + 240] = self.pager
        return bytes(m)
