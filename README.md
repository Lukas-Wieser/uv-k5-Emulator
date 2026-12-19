# uv-k5-sim

Emulator für das Quansheng UV-K5 (DP32G030, Cortex-M0, BK4819, ST7565): führt ein fertiges Firmware-`.bin` auf dem PC aus, liefert Display-Screenshots als PNG.

Stand: Kern, Tastatur, Skriptsprache, BK4819 (RSSI, 5-Ton), Live-Ansicht im Browser (`--serve`), EEPROM-Builder. Kern, SysTick, GPIO, I2C-EEPROM, SPI0 + ST7565, BK4819-Stub (nur Register), SARADC-Stub. Die Pager-Firmware bootet bis zum Home-Screen.

```
pip install unicorn pillow
python -m uvk5sim path/to/firmware.bin --run-ms 1500 --shot screen.png
```

Aufbau: `machine.py` (Unicorn, MMIO-Bus, Exceptions), `systick.py`, `gpio.py`, `i2c.py` (Bit-Bang-Bus, EEPROM, BK1080), `bk4819.py`, `display.py`, `adc.py`, `system.py` (Verdrahtung).
Offen: Tastatur, UART/CHIRP, BK4819-Verhalten (RSSI, 5-Ton), Skriptsprache, Golden-Vergleich/CI.

## Live-Ansicht
```
python -m uvk5sim fw.bin --eeprom image.bin --serve      # http://localhost:8080
```
Display live, Tasten per Maus/PC-Tastatur, RSSI-Regler, 5-Ton-Knopf. Audio-Eingang (Mikrofon, Line-In, virtuelles Kabel) oder WAV-Datei: der Browser decodiert ZVEI-1 per Goertzel und speist den emulierten BK4819 (Pegel wird zu RSSI).

## Skripte
`python -m uvk5sim fw.bin --script s.txt --outdir shots/` mit `wait`, `key`, `keys`, `down/up`, `rssi`, `zvei`, `shot` (siehe `uvk5sim/script.py`). EEPROM-Images: `uvk5sim/eeprom_image.py`.

## Windows-Paket
GitHub Actions baut `uv-k5-sim-windows.zip` (Artefakt des Workflows `build-exe`, bei Tags `v*` als Release-Datei). Entpacken, `uv-k5-sim.exe` starten: Die Live-Ansicht öffnet sich im Browser; **Firmware laden** nimmt das Roh-Image und das gepackte, flashbare `.bin` aus `build.py`. EEPROM laden/speichern und Neustart sind ebenfalls in der Oberfläche.

Die exe ist nur ein kleiner Starter für das mitgelieferte, portable Python (`python/`). Unicorn stürzt in einem mit PyInstaller eingefrorenen Prozess unter Windows ab (in CI reproduziert), deshalb läuft der Emulator selbst auf normalem Python. Fehler landen in `uv-k5-sim-error.log` bzw. `uv-k5-sim-crash.log` neben der exe.
