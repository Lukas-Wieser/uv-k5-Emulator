"""Bootloader model: flash an image the way the k5 flash tool does and check the result."""
import struct
import sys
import time

sys.path.insert(0, ".")
from uvk5sim.bootloader import Bootloader, encode, _xor  # noqa: E402


def frames(raw):
    out, buf = [], bytearray(raw)
    while True:
        i = buf.find(b"\xAB\xCD")
        if i < 0 or len(buf) < i + 4:
            return out
        size = buf[i + 2] | buf[i + 3] << 8
        end = i + 4 + size + 4
        if len(buf) < end:
            return out
        msg = _xor(bytes(buf[i + 4:i + 4 + size]))
        out.append((msg[0] | msg[1] << 8, msg[4:]))
        del buf[:end]


def main(fw_path):
    img = open(fw_path, "rb").read()
    done = {}
    bl = Bootloader(lambda image: done.setdefault("img", image), log=lambda *a: None)
    bl.poll()
    ann = frames(bytes(bl.tx))
    assert ann and ann[0][0] == 0x0518 and ann[0][1][0x10:0x17] == b"2.00.06", ann
    bl.tx.clear()
    bl.rx.extend(encode(0x0530, b"*.01.23".ljust(16, b"\0")))
    end_block = (len(img) + 0xFF) // 0x100 * 0x100
    for off in range(0, len(img), 0x100):
        chunk = img[off:off + 0x100]
        body = (bytes([0x8A, 0x8D, 0x9F, 0x1D, off >> 8, off & 0xFF, end_block >> 8, 0])
                + struct.pack("<H", len(chunk)) + b"\0\0" + chunk.ljust(0x100, b"\0"))
        bl.rx.extend(encode(0x0519, body))
        bl.poll()
        acks = frames(bytes(bl.tx))
        bl.tx.clear()
        assert acks and acks[-1][0] == 0x051A and acks[-1][1][4] == off >> 8 and acks[-1][1][5] == off & 0xFF
    time.sleep(0.6)
    bl.poll()
    assert done["img"] == img, "flashed image differs"
    print(f"flashed {len(img)} bytes: identical")


if __name__ == "__main__":
    main(sys.argv[1])
