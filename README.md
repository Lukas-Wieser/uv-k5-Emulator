# uv-k5-Emulator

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

Lautsprecher: "Ton an" spielt den Audio-Ausgang im Browser (Ausgabegerät wählbar). Hörbar ist, was die Firmware bei eingeschaltetem Verstärker (GPIOC4) ausgibt: BK4819-Tongenerator (Alarm, Sirene, Pieptöne, Pager-Lautstärke über die Tonverstärkung) und im Empfang die simulierten 5-Ton-Folgen. UKW-Radio (BK1080) und echtes Empfangsaudio sind nicht nachgebildet.

## Skripte
`python -m uvk5sim fw.bin --script s.txt --outdir shots/` mit `wait`, `key`, `keys`, `down/up`, `rssi`, `zvei`, `shot` (siehe `uvk5sim/script.py`). EEPROM-Images: `uvk5sim/eeprom_image.py`.

## Windows-Paket
GitHub Actions baut `uv-k5-emulator-windows.zip` (Artefakt des Workflows `package`, bei Tags `v*` als Release-Datei). Entpacken, `start.bat` starten: Die Live-Ansicht öffnet sich im Browser; **Firmware laden** nimmt das Roh-Image und das gepackte, flashbare `.bin` aus `build.py`. EEPROM laden/speichern und Neustart sind ebenfalls in der Oberfläche.

`start.bat` startet nur das mitgelieferte, portable Python (`python/`). Ein mit PyInstaller eingefrorenes Unicorn stürzt unter Windows ab (in CI reproduziert), daher keine exe. Fehler landen in `uv-k5-emulator-error.log` bzw. `uv-k5-emulator-crash.log` neben der bat.

## UART / CHIRP

Der Emulator modelliert UART1 (Programmierkabel, 38400 8N1) samt DMA-Ring der Firmware. Mit der Pager-Firmware laufen Identifikation, EEPROM lesen und schreiben (CHIRP-Klonprotokoll) über den Emulator; `tests/test_uart.py` prüft das (8 KB lesen = EEPROM-Inhalt, 8 Byte schreiben).

- **Standard in `start.bat`:** `--serial COM9`. Fehlt COM9, läuft der Emulator trotzdem (Hinweis in der Konsole).
- **TCP (optional):** `start.bat --uart-tcp 5039` stellt den UART auf `tcp://127.0.0.1:5039` bereit.
- **COM-Port (für CHIRP, Windows):** mit [com0com](https://sourceforge.net/projects/com0com/) ein Paar anlegen (z. B. COM9 <-> COM6), `start.bat` starten (nutzt COM9), in CHIRP COM6 wählen. Anderer Port: `start.bat --serial COMx` (letzte Angabe gewinnt). (`pyserial` ist im Paket enthalten.)
- Unter Linux: `socat -d -d pty,raw,echo=0 pty,raw,echo=0` liefert ein Paar; ein Ende an `--serial`, das andere in CHIRP.
- CHIRP wartet nur 0,5 s auf jede Antwort. Antwortet der Emulator später (zu langsamer PC), wird die Antwort verworfen und in der Statuszeile gezählt, damit CHIRP beim nächsten Versuch nicht die alte Antwort liest. `--uart-log` zeigt pro Antwort die Latenz.

Die Brücke liefert Bytes mit der echten Baudrate in den Ring; die Firmware sieht einen normalen UART-Strom. Nach dem Laden einer anderen Firmware bleibt die Brücke bestehen. Der EEPROM-Inhalt lässt sich danach wie gewohnt über die Oberfläche speichern.

## Zuletzt geladener Stand

Die Live-Ansicht merkt sich die zuletzt geladene Firmware und den EEPROM-Inhalt in `uv-k5-emulator-data/` (neben `start.bat`, bzw. im Arbeitsverzeichnis; anderer Ort über `UVK5_DATA`). Beim Start ohne Firmware-Argument wird damit weitergemacht. EEPROM-Änderungen der Firmware (und über CHIRP) werden automatisch gesichert. Zum Zurücksetzen den Ordner löschen.

## Bootloader-Modus

Wie beim Gerät (Einschalten mit PTT) meldet sich der Emulator als Bootloader und nimmt eine Firmware über das Flash-Protokoll an (`k5 flash`, `build.py` o. Ä. über COM-Port bzw. TCP-Brücke). Aktivieren mit dem Button **Bootloader** oder `start.bat --bootloader`. Nach dem letzten Block startet die neue Firmware sofort (am Gerät wäre ein Neustart nötig); der EEPROM-Inhalt bleibt erhalten. Verwendet wird das rohe `.bin` (nicht `.packed.bin`), wie bei der echten Hardware. Der Bootloader ist ein Software-Modell des Protokolls, kein Originalcode.

Buttons **Firmware löschen** (entfernt Firmware und gemerkte Firmware, EEPROM bleibt) und **Speicher löschen** (EEPROM komplett 0xFF, Firmware startet neu).
