"""CHIRP-style clone protocol over the emulated UART (needs /tmp/main.bin-like pager firmware)."""
import sys
from uvk5sim.firmware import load_firmware
from uvk5sim.system import Radio

OBF = bytes([0x16, 0x6C, 0x14, 0xE6, 0x2E, 0x91, 0x0D, 0x40, 0x21, 0x35, 0xD5, 0x40, 0x13, 0x03, 0xE9, 0x80])


def crc16(d):
    c = 0
    for b in d:
        c ^= b << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
    return c


def frame(msg):
    crc = crc16(msg)
    body = bytes(b ^ OBF[i % 16] for i, b in enumerate(msg + bytes([crc & 0xFF, crc >> 8])))
    return b"\xAB\xCD" + bytes([len(msg), 0]) + body + b"\xDC\xBA"


def unframe(raw):
    assert raw[:2] == b"\xAB\xCD" and raw[-2:] == b"\xDC\xBA", raw[:8].hex()
    n = raw[2]
    dec = bytes(b ^ OBF[i % 16] for i, b in enumerate(raw[4:4 + n + 2]))
    assert crc16(dec[:n]) == dec[n] | dec[n + 1] << 8
    return dec[:n]


def exchange(r, msg, ms=400):
    r.uart.tx.clear()
    r.uart.rx.extend(frame(msg))
    r.run_ms(ms)
    return unframe(bytes(r.uart.tx))


def main(fw_path):
    r = Radio(load_firmware(open(fw_path, "rb").read()))
    r.run_ms(2500)
    hello = exchange(r, bytes([0x14, 0x05, 4, 0, 0x6A, 0x39, 0x57, 0x64]))
    print("hello:", hello[4:].split(b"\0")[0])
    assert hello[:2] == b"\x15\x05"
    ee = bytearray()
    for a in range(0, 0x2000, 0x80):
        rep = exchange(r, bytes([0x1B, 5, 8, 0, a & 0xFF, a >> 8, 0x80, 0, 0, 0, 0, 0]), ms=100)
        assert rep[:2] == b"\x1C\x05" and rep[4] | rep[5] << 8 == a
        ee += rep[8:]
    assert bytes(ee) == bytes(r.eeprom.mem), "EEPROM read mismatch"
    print("read 8 KB: identical")
    blk = bytes(range(0x40, 0x48))
    ack = exchange(r, bytes([0x1D, 5, 16, 0, 0x00, 0x03, 8, 0, 0, 0, 0, 0]) + blk, ms=200)
    assert ack[:2] == b"\x1E\x05"
    assert bytes(r.eeprom.mem[0x300:0x308]) == blk
    print("write 8 bytes at 0x0300: ok")


if __name__ == "__main__":
    main(sys.argv[1])
