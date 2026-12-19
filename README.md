# uv-k5-sim

Emulator für das Quansheng UV-K5 (DP32G030, Cortex-M0, BK4819, ST7565): führt ein fertiges Firmware-`.bin` auf dem PC aus, liefert Display-Screenshots als PNG.

Stand: Kern, SysTick, GPIO, I2C-EEPROM, SPI0 + ST7565, BK4819-Stub (nur Register), SARADC-Stub. Die Pager-Firmware bootet bis zum Home-Screen.

```
pip install unicorn pillow
python -m uvk5sim path/to/firmware.bin --run-ms 1500 --shot screen.png
```

Aufbau: `machine.py` (Unicorn, MMIO-Bus, Exceptions), `systick.py`, `gpio.py`, `i2c.py` (Bit-Bang-Bus, EEPROM, BK1080), `bk4819.py`, `display.py`, `adc.py`, `system.py` (Verdrahtung).
Offen: Tastatur, UART/CHIRP, BK4819-Verhalten (RSSI, 5-Ton), Skriptsprache, Golden-Vergleich/CI.
