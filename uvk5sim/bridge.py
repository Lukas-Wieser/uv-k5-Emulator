"""Connects the emulated UART to the outside world: a TCP port and/or a (virtual) COM port.

CHIRP needs a serial port. On Windows create a virtual pair with com0com (e.g. COM11 <-> COM12),
start the simulator with `--serial COM11` and select COM12 in CHIRP.
"""
import socket
import threading
import time


class Bridge:
    def __init__(self, get_uart, serial_port=None, tcp_port=None, log=print):
        self.get_uart = get_uart       # callable -> current Uart (the radio is replaced on firmware load)
        self.log = log
        self.sinks = []                # objects with write(bytes)
        self.lock = threading.Lock()
        self.running = True
        threading.Thread(target=self._pump, daemon=True).start()
        if serial_port:
            try:
                self._open_serial(serial_port)
            except Exception as e:      # port missing (no com0com pair yet): keep running without it
                self.log(f"COM port {serial_port} not available: {e}")
        if tcp_port:
            self._listen(tcp_port)

    # -- TX: emulator -> outside ------------------------------------------------
    def _pump(self):
        while self.running:
            u = self.get_uart()
            data = bytearray()
            while u is not None and u.tx:
                data.append(u.tx.popleft())
            if data:
                with self.lock:
                    sinks = list(self.sinks)
                for s in sinks:
                    try:
                        s.write(bytes(data))
                    except Exception:
                        self._drop(s)
            time.sleep(0.003)

    def _drop(self, s):
        with self.lock:
            if s in self.sinks:
                self.sinks.remove(s)

    # -- RX: outside -> emulator ------------------------------------------------
    def _feed(self, data):
        u = self.get_uart()
        if u is not None:
            u.rx.extend(data)

    def _open_serial(self, name):
        import serial   # pyserial
        port = serial.Serial(name, 38400, timeout=0.05, write_timeout=1)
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
                    d = port.read(256)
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
