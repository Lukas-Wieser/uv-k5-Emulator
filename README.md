# uv-k5-Emulator

A PC emulator for the **Quansheng UV-K5** handheld radio. It runs an unmodified firmware image
(`.bin`) on your computer. You can watch and operate the display in the browser, feed in radio signals and
5-tone (ZVEI) sequences, hear the speaker, and connect CHIRP or a flash tool over a (virtual) serial
port. No radio is needed.

It was written to develop and test the [UV-K5 Feuerwehr-Pager firmware](https://github.com/Lukas-Wieser/uv-k5-Feuerwehr-Pager),
but it is firmware-independent: anything built for the DP32G030 that uses the UV-K5 hardware the usual way
should boot.

> **Supported hardware: UV-K5 V1/V2 (DP32G030 CPU) only.** Firmware for the UV-K1 and UV-K5 V3
> (Puya PY32F071 CPU, firmware starting at `0x08000000`, e.g. builds of
> [uv-k1-k5v3-firmware-custom](https://github.com/armel/uv-k1-k5v3-firmware-custom)) does not run yet. That
> hardware has different peripherals and an SPI flash instead of the EEPROM. The emulator rejects such
> images with a message. **Support for the UV-K5 V3 and UV-K1 is coming soon.**

> Not affiliated with Quansheng. This is a hobby project. Timing and RF behaviour are approximations, so
> always confirm results on a real radio.

![Live view: an alarm after a received 5-tone sequence, speaker on](docs/live-view.png)

![Display screenshots: home screen, settings menu, alarm](docs/screens.png)

*Home screen, settings menu and alarm display of the [pager firmware](https://github.com/Lukas-Wieser/uv-k5-Feuerwehr-Pager),
taken headless with `--shot` and a demo EEPROM built with `uvk5sim/eeprom_image.py`.*

## Features

- **CPU**: ARM Cortex-M0 (DP32G030) on [Unicorn](https://www.unicorn-engine.org/). It counts 1 instruction
  as 1 cycle at 48 MHz, and interrupts are injected by hand.
- **Peripherals**: SysTick, GPIO A/B/C, the bit-banged I²C bus with the 24C64 EEPROM and BK1080, SPI0
  with the ST7565 display (128×64), the SARADC (battery), the key matrix and PTT, UART1 with its RX DMA ring,
  and a model of the BK4819 register interface (RSSI, 5-tone decoder flags, tone generator).
- **Live view in the browser**:
  - Display, keypad (mouse or PC keyboard), and an RSSI slider.
  - Sending 5-tone sequences, by button or by decoding real audio: from a microphone, line-in or WAV file,
    the browser decodes ZVEI-1 and feeds the result to the emulated BK4819.
  - **Speaker output**: tones, alarms and sirens from the BK4819 tone generator, plus received 5-tone
    sequences.
  - English or German interface.
- **CHIRP / serial port**: the UART is bridged to a COM port or a TCP socket, so CHIRP can read and write
  the EEPROM like on the real radio.
- **Bootloader mode**: the emulator announces itself like the radio's bootloader (power on with PTT held)
  and accepts a firmware through the normal flash protocol.
- **Persistence**: the last firmware and the EEPROM content are kept between runs.
- **Headless use**: run for N ms and take a PNG screenshot, or run a small script of key presses,
  signals and screenshots (for regression tests).

## Quick start (Windows)

1. Download `uv-k5-emulator-windows.zip` from the [Releases](../../releases) page and unzip it. It contains
   a portable Python, so nothing needs to be installed.
2. Run `start.bat`. The live view opens at <http://localhost:8080>.
3. Click **Load firmware** and choose a firmware `.bin`. Both the raw image and the packed (flashable)
   image work.

`start.bat` connects the UART to `COM9` by default (see [CHIRP](#chirp-and-the-serial-port)). Extra
arguments are passed on, so for example `start.bat --serial COM5 --speed 2` works.

## Quick start (Python, any OS)

Python 3.10 or newer:

```
pip install -r requirements.txt
python -m uvk5sim                                   # live view, empty
python -m uvk5sim firmware.bin --eeprom eeprom.bin --serve
python -m uvk5sim firmware.bin --run-ms 3000 --shot screen.png   # headless screenshot
```

`python -m uvk5sim --help` lists all options.

## Live view

| Area | What it does |
|---|---|
| Toolbar | Load firmware or EEPROM, save EEPROM, restart, enter bootloader mode, clear firmware, clear EEPROM (all `0xFF`), quit the emulator (saves the EEPROM), switch the language |
| Display | Live LCD. Below it: virtual time, speed and UART status |
| Keys | Click the keys, or use the PC keyboard: digits, `Enter` = MENU, `Esc` = EXIT, arrow keys, `Space` = PTT |
| Receive | RSSI slider (signal level in dBm), and sending a 5-tone sequence at a given level (`P` = 600 ms pause, e.g. `30108P30108`), optionally followed by a siren double tone (fire, test, civil protection alarm / warning / all clear; Austrian frequencies, audible only) |
| Speaker | Plays what the radio's speaker would play (amplifier on, GPIOC4). Output device and volume can be chosen |
| Audio input | Decodes ZVEI-1 from a microphone, line-in, virtual cable or WAV file in the browser, and passes the tones and the level to the emulator |

The language is English by default. The **DE/EN** button switches it, and the browser remembers the choice.

## CHIRP and the serial port

The emulator models UART1 (programming cable, 38400 8N1). With the pager firmware, CHIRP identification,
EEPROM read and EEPROM write work through the emulator.

- **Windows**: create a virtual port pair with [com0com](https://sourceforge.net/projects/com0com/), for
  example `COM9 <-> COM6`. Start the emulator on one end (`start.bat` uses `COM9`) and choose the other
  end (`COM6`) in CHIRP.
- **Linux/macOS**: `socat -d -d pty,raw,echo=0 pty,raw,echo=0` creates a pair. Pass one end to `--serial`
  and give the other to CHIRP.
- **TCP**: `--uart-tcp 5039` offers the UART on `tcp://127.0.0.1:5039`.
- `--uart-log` prints every transfer, with time stamps and reply latency.

CHIRP waits only 0.5 s for each reply, so while a host is talking the emulator runs faster than real time.
A reply that would still arrive too late is dropped and counted in the status line, so that CHIRP
does not read it as the answer to its next request.

## Bootloader mode

Click **Bootloader** or start with `--bootloader`. The emulator then announces itself like the radio's
bootloader and accepts a firmware image through the usual flash protocol, for example `k5 flash`,
`build.py` or any UV-K5 flasher over the COM port or TCP bridge. It accepts the raw image, as the real
bootloader does. After the last block the new firmware starts at once, and the EEPROM is kept. The
bootloader is a model of the protocol, not original code.

## Saved state

The live view keeps the last firmware and EEPROM in `uv-k5-emulator-data/`, next to `start.bat` or in the
working directory. Set `UVK5_DATA` to use another folder. Changes the firmware or CHIRP make to the EEPROM
are saved automatically. Delete the folder to start fresh.

## Scripts (headless)

```
python -m uvk5sim firmware.bin --eeprom eeprom.bin --script test.txt --outdir shots/
```

```
wait 500            # virtual milliseconds
key MENU            # tap a key (MENU, EXIT, UP, DOWN, F, STAR, 0-9, SIDE1, SIDE2, PTT)
key F long          # hold for 700 ms
keys 1234           # tap several digits
down PTT / up PTT   # hold / release
rssi -80            # fixed signal level in dBm (off = noise floor)
zvei 12345 -60      # receive a 5-tone sequence (level optional, P = pause)
shot home.png       # save the display as PNG
```

`uvk5sim/eeprom_image.py` builds EEPROM images for the pager firmware (channels, settings, sequences).

## Limitations

- Only UV-K5 V1/V2 hardware (DP32G030) for now. UV-K1 / UV-K5 V3 (PY32F071) support is coming soon.
- Timing is approximate: 1 instruction = 1 cycle, and busy-wait delay loops are shortened.
- No transmitter, no real receiver audio, and no FM broadcast audio (BK1080). The BK4819 is modelled
  only as far as the firmware needs it: registers, RSSI, 5-tone decoder and tone generator.
- The backlight PWM, watchdog and flash writes from the firmware itself are not modelled.

## Project layout

```
uvk5sim/
  machine.py      Unicorn core, MMIO bus, exceptions, time model
  systick.py gpio.py i2c.py display.py adc.py keypad.py uart.py bk4819.py
  system.py       wiring of the radio (Radio class)
  live.py         browser live view (HTTP server, page, persistence)
  bridge.py       UART <-> COM port / TCP
  bootloader.py   bootloader protocol model
  script.py       headless scripts
  eeprom_image.py EEPROM builder for the pager firmware
tests/            UART/CHIRP and bootloader tests, Windows smoke test
start.bat         launcher of the Windows package
```

Tests: `python tests/test_uart.py tests/fw/pager-main.bin` and
`python tests/test_bootloader.py tests/fw/pager-main.bin`. `tests/fw/pager-main.bin` is a build of the
[pager firmware](https://github.com/Lukas-Wieser/uv-k5-Feuerwehr-Pager) (Apache-2.0).

The Windows package is built by the GitHub Actions workflow `package`. Start it manually with a version bump
(patch/minor/major), and it creates the tag and the release.

## Related projects

- [sq5bpf/k5emulator](https://github.com/sq5bpf/k5emulator) (GPL-3.0) is a different kind of tool. It does
  not emulate the CPU and does not run any firmware. Instead it plays the radio towards the programming
  software over the serial port, which is useful for reverse-engineering the EEPROM layout and the clone
  protocol. It has no display, keys or audio. uv-k5-Emulator runs the actual firmware, so display, keys,
  the receiver model, audio and the firmware's own serial protocol all behave as the firmware decides.

## Support the project

If the emulator is useful to you, you can support its development:

<a href="https://buymeacoffee.com/lukas.wieser"><img src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" alt="Buy Me a Coffee: support this project" height="48"></a>

## License

[Mozilla Public License 2.0](LICENSE).

The Windows package also contains third-party software under its own licenses: Python (PSF License),
[Unicorn](https://github.com/unicorn-engine/unicorn) (GPL-2.0, source on GitHub and PyPI), Pillow
(MIT-CMU) and pyserial (BSD-3-Clause).
