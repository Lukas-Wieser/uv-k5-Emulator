"""A blank EEPROM gets default battery calibration (stock firmwares otherwise see an empty battery)."""
import sys
from uvk5sim.firmware import load_firmware
from uvk5sim.system import Radio

fw = load_firmware(open(sys.argv[1], "rb").read())
r = Radio(fw)
cal = bytes(r.eeprom.mem[0x1F40:0x1F4C])
assert cal[6:8] == (1900).to_bytes(2, "little"), cal.hex()
assert not r.eeprom.dirty

mine = bytearray(b"\xff" * 0x2000)
mine[0x1F46:0x1F48] = (2086).to_bytes(2, "little")      # a real radio's own calibration stays untouched
r = Radio(fw, bytes(mine))
assert bytes(r.eeprom.mem[0x1F46:0x1F48]) == (2086).to_bytes(2, "little")
print("default battery calibration: ok")
