"""UART1 (programming cable, 38400 8N1) with the RX DMA ring the K5 firmware uses.

TX: bytes written to TDR are collected in `tx` (thread-safe deque).
RX: bytes appended to `rx` are delivered at the real baud rate into the firmware's DMA
ring buffer (DMA channel 0 destination), exactly where the DMA controller would put them.
"""
from collections import deque

from .machine import Peripheral

CYCLES_PER_BYTE = 48_000_000 * 10 // 38400   # start + 8 data + stop bit
RING = 256                                   # firmware configures CH0 length 0xFF (256 bytes)


class Dma(Peripheral):
    """Only what the UART RX ring needs: channel 0 destination address and write counter."""
    base = 0x40001000
    size = 0x200
    CH0_MDADDR = 0x10C
    CH0_ST = 0x110

    def __init__(self):
        self.mdaddr = 0
        self.count = 0      # bytes delivered since the channel was set up

    def read(self, off, size):
        if off == self.CH0_ST:
            return self.count & 0xFFF
        return None

    def write(self, off, size, val):
        if off == self.CH0_MDADDR:
            self.mdaddr = val
            self.count = 0
        return False        # keep the value in the generic register shadow too


class Uart(Peripheral):
    base = 0x4006B800
    size = 0x800
    TDR, IF = 0x08, 0x14
    IF_TXFIFO_EMPTY = 1 << 13
    IF_RXFIFO_EMPTY = 1 << 10

    def __init__(self, machine, dma):
        self.m = machine
        self.dma = dma
        self.tx = deque()
        self.rx = deque()
        self.next_rx = 0
        self.last_host = float("-inf")   # monotonic time of the last byte from the host
        self.reset_at = None     # monotonic time for a restart after CHIRP's "reset radio" (0x05DD)
        self.host_seen = False   # set by the bridge on the first byte from the host (see Bridge._pump)

    def read(self, off, size):
        if off == self.IF:
            return self.IF_TXFIFO_EMPTY | self.IF_RXFIFO_EMPTY   # TX never blocks; RX goes through the DMA
        return None

    def write(self, off, size, val):
        if off == self.TDR:
            self.tx.append(val & 0xFF)
            return True
        if off == self.IF:
            return True     # write-1-to-clear flags: nothing to clear
        return False

    def tick(self):
        """Move at most one received byte into the DMA ring when its time has come."""
        if not self.rx or self.m.cycles < self.next_rx or not self.dma.mdaddr:
            return
        b = self.rx.popleft()
        self.m.uc.mem_write(self.dma.mdaddr + self.dma.count % RING, bytes([b]))
        self.dma.count += 1
        self.next_rx = self.m.cycles + CYCLES_PER_BYTE
