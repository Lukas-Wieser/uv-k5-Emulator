"""Connects the emulated UART to the outside world: a TCP port and/or a (virtual) COM port.

CHIRP needs a serial port. On Windows create a virtual pair with com0com (e.g. COM11 <-> COM12),
start the simulator with `--serial COM11` and select COM12 in CHIRP.
"""
import socket
import threading
import time


LATE = 0.48     # s; CHIRP waits 0.5 s for a reply


class Bridge:
    def __init__(self, get_uart, serial_port=None, tcp_port=None, log=print, verbose=False):
        self.get_uart = get_uart       # callable -> current Uart (the radio is replaced on firmware load)
        self.log = log
        self.verbose = verbose    # log every transfer (slow on a Windows console, off by default)
        self.sinks = []                # objects with write(bytes)
        self.lock = threading.Lock()
        self.running = True
        self.n_rx = 0           # bytes from the outside to the emulated radio
        self.n_tx = 0           # bytes from the radio to the outside
        self.ports = []
        self.bl_logged = False
        self.t0 = time.monotonic()
        self.t_host = 0.0       # time of the last byte from the host (for the reply latency in the log)
        self.scan = b""         # tail of the host stream, to spot CHIRP's reset command
        self.late = None        # current reply came too late and is being dropped (None = no reply open)
        self.n_late = 0
        threading.Thread(target=self._pump, daemon=True).start()
        if serial_port:
            try:
                self._open_serial(serial_port)
            except Exception as e:      # port missing (no com0com pair yet): keep running without it
                self.log(f"COM port {serial_port} not available: {e}")
        if tcp_port:
            self._listen(tcp_port)

    def status(self):
        late = f", {self.n_late} late replies dropped" if self.n_late else ""
        return f"UART {', '.join(self.ports) or 'off'}: rx {self.n_rx} B / tx {self.n_tx} B{late}"

    # -- TX: emulator -> outside ------------------------------------------------
    def _pump(self):
        while self.running:
            u = self.get_uart()
            data = bytearray()
            while u is not None and u.tx:
                data.append(u.tx.popleft())
            if data and not getattr(u, "host_seen", True):
                # Output before the host ever spoke (the firmware's boot banner) would sit in front of
                # the first reply and desynchronise CHIRP's fixed-size reads: drop it.
                if self.verbose:
                    self.log(f"UART: {len(data)} bytes of start-up output dropped")
                data.clear()
            if data and getattr(u, "version", None) is None:
                # A reply that starts after CHIRP's 0.5 s timeout would sit in CHIRP's input buffer and
                # be read as the answer to its next request: every later attempt would fail until the
                # port is reopened. Drop such a reply completely (up to its frame end DC BA).
                lat = time.monotonic() - self.t_host
                if self.late is None:
                    self.late = self.t_host > 0 and LATE < lat < 5.0
                    if self.late:
                        self.n_late += 1
                        self.log(f"{self._ts()} UART: reply {lat * 1000:.0f} ms after the request dropped "
                                 f"(host timeout 500 ms, emulator too slow)")
                late = self.late
                if bytes(data[-2:]) == b"\xdc\xba":
                    self.late = None
                if late:
                    data.clear()
            if data:
                with self.lock:
                    sinks = list(self.sinks)
                self.n_tx += len(data)
                bl = getattr(u, "version", None) is not None
                for s in sinks:
                    try:
                        s.write(bytes(data))
                    except Exception:
                        self._drop(s)
                # log only after delivery: a slow console must never delay a reply
                if bl:      # bootloader: one line instead of one per announcement
                    if self.verbose and not self.bl_logged:
                        self.log("UART: bootloader mode, announcing (further announcements not logged)")
                        self.bl_logged = True
                else:
                    self.bl_logged = False
                    if self.verbose:
                        lat = time.monotonic() - self.t_host
                        self.log(f"{self._ts()} UART radio -> host: {len(data)} bytes, {lat * 1000:.0f} ms after last host byte  {bytes(data[:12]).hex(' ')}")
            time.sleep(0.003)

    def _drop(self, s):
        with self.lock:
            if s in self.sinks:
                self.sinks.remove(s)

    # -- RX: outside -> emulator ------------------------------------------------
    def _feed(self, data):
        u = self.get_uart()
        self.n_rx += len(data)
        self.t_host = time.monotonic()
        self.late = None
        # CHIRP ends an upload with message 0x05DD ("reset radio"): the stock firmware then reboots.
        # Frame AB CD len 00 + payload XOR 16 6C ...: message id DD 05 -> CB 69 on the wire.
        self.scan = (self.scan + bytes(data))[-512:]
        i = self.scan.find(b"\xab\xcd")
        while i >= 0 and len(self.scan) >= i + 6:
            if self.scan[i + 2] <= 8 and self.scan[i + 3] == 0 and self.scan[i + 4:i + 6] == b"\xcb\x69":
                if u is not None and hasattr(u, "reset_at"):
                    u.reset_at = time.monotonic() + 0.3
                    self.log(f"{self._ts()} UART: CHIRP reset command, restarting the radio")
                self.scan = self.scan[i + 6:]
                i = self.scan.find(b"\xab\xcd")
            else:
                i = self.scan.find(b"\xab\xcd", i + 1)
        if u is not None:
            u.host_seen = True
            u.last_host = self.t_host
            u.rx.extend(data)
        if self.verbose:
            self.log(f"{self._ts()} UART host -> radio: {len(data)} bytes  {bytes(data[:12]).hex(' ')}")

    def _ts(self):
        return f"[{time.monotonic() - self.t0:8.3f}]"

    def _open_serial(self, name):
        import serial   # pyserial
        port = serial.Serial(name, 38400, timeout=0.05, write_timeout=1)
        self.ports.append(name)
        self.log(f"UART bridged to {name}")

        class Sink:
            def write(self, b):
                port.write(b)
        sink = Sink()
        with self.lock:
            self.sinks.append(sink)

        def reader():
            while self.running:
                try:
                    d = port.read(max(1, port.in_waiting))
                except Exception:
                    break
                if d:
                    self._feed(d)
        threading.Thread(target=reader, daemon=True).start()

    def _listen(self, tcp_port):
        srv = socket.socket()
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", tcp_port))
        srv.listen(1)
        self.ports.append(f"tcp {tcp_port}")
        self.log(f"UART on tcp://127.0.0.1:{tcp_port}")

        def accept():
            while self.running:
                c, _ = srv.accept()

                class Sink:
                    def write(self, b, c=c):
                        c.sendall(b)
                sink = Sink()
                with self.lock:
                    self.sinks.append(sink)
                threading.Thread(target=self._read_sock, args=(c, sink), daemon=True).start()
        threading.Thread(target=accept, daemon=True).start()

    def _read_sock(self, c, sink):
        while self.running:
            try:
                d = c.recv(256)
            except OSError:
                break
            if not d:
                break
            self._feed(d)
        self._drop(sink)
        c.close()
