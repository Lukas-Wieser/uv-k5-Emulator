"""Software model of the UV-K5 bootloader (power on with PTT held).

Speaks the framed bootloader protocol over an UART-like object (tx/rx deques): announces itself
with 0x0518, accepts the 0x0530 version message and 0x0519 blocks of 256 bytes, acknowledges each
block with 0x051A. When the last block is written, `on_done(image)` is called (the real radio would
wait for a power cycle; the emulator starts the new firmware right away).
"""
import struct
import time
from collections import deque

BLOCK = 0x100
MAX_FLASH = 0xF000
OBF = bytes([0x16, 0x6C, 0x14, 0xE6, 0x2E, 0x91, 0x0D, 0x40, 0x21, 0x35, 0xD5, 0x40, 0x13, 0x03, 0xE9, 0x80])


def _xor(data):
    return bytes(b ^ OBF[i % 16] for i, b in enumerate(data))


def _crc(data):
    c = 0
    for b in data:
        c ^= b << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
    return c


def encode(msg_id, body):
    msg = struct.pack("<HH", msg_id, len(body)) + body
    return b"\xAB\xCD" + struct.pack("<H", len(msg)) + _xor(msg + struct.pack("<H", _crc(msg))) + b"\xDC\xBA"


class Bootloader:
    def __init__(self, on_done, version="2.00.06", log=print):
        self.tx = deque()
        self.rx = deque()
        self.on_done = on_done
        self.version = version
        self.log = log
        self.buf = bytearray()
        self.image = bytearray(MAX_FLASH)
        self.size = 0
        self.flashing = False
        self.next_announce = 0.0
        self.done_at = None
        self.progress = 0

    def poll(self):
        """Call regularly (a few times per second at least)."""
        now = time.monotonic()
        while self.rx:
            self.buf.append(self.rx.popleft())
        while True:
            m = self._parse()
            if m is None:
                break
            self._handle(*m)
        if not self.flashing and now >= self.next_announce:
            body = bytearray(0x20)
            body[0x10:0x10 + len(self.version)] = self.version.encode()
            self.tx.extend(encode(0x0518, bytes(body)))
            self.next_announce = now + 0.5
        if self.done_at is not None and now >= self.done_at:
            self.done_at = None
            self.on_done(bytes(self.image[:self.size]))

    def _parse(self):
        b = self.buf
        while True:
            i = b.find(b"\xAB\xCD")
            if i < 0:
                del b[:max(0, len(b) - 1)]
                return None
            del b[:i]
            if len(b) < 4:
                return None
            size = b[2] | b[3] << 8
            if size > 0x200:
                del b[:2]
                continue
            end = 4 + size + 4
            if len(b) < end:
                return None
            frame = bytes(b[:end])
            if frame[-2:] != b"\xDC\xBA":
                del b[:2]
                continue
            del b[:end]
            msg = _xor(frame[4:4 + size])
            if len(msg) < 4:
                continue
            mid, blen = struct.unpack_from("<HH", msg)
            return mid, msg[4:4 + blen]

    def _handle(self, mid, body):
        if mid == 0x0530:
            self.log(f"bootloader: host version {body.split(bytes(1))[0].decode(errors='replace')}")
            self.flashing = True
        elif mid == 0x0519 and len(body) >= 12:
            self.flashing = True
            offset = body[4] << 8 | body[5]
            end_block = body[6] << 8
            length = struct.unpack_from("<H", body, 8)[0]
            data = body[12:12 + BLOCK]
            if offset + len(data) > MAX_FLASH:
                return
            self.image[offset:offset + len(data)] = data
            self.size = max(self.size, offset + min(length, len(data)))
            self.progress = self.size
            self.tx.extend(encode(0x051A, bytes([0x8A, 0x8D, 0x9F, 0x1D, offset >> 8, offset & 0xFF, 0, 0])))
            if offset + BLOCK >= end_block:
                self.done_at = time.monotonic() + 0.5
