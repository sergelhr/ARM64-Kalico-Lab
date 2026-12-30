import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import read_cold_sensors as b

class Bench(unittest.TestCase):
    def state(self):
        d={s:{"temperature":22.,"measured_min_temp":21.9,"measured_max_temp":22.1} for s in b.SENSOR_NAMES}
        d["heaters"]={"available_heaters":[],"available_sensors":list(b.SENSOR_NAMES)}
        for board,chip in zip(b.BOARDS,("stm32h723xx","stm32f072xb")):
            d[board]={"app":"Kalico","mcu_version":b.VERSION,"mcu_constants":{"MCU":chip}}
        return d
    def test_validate(self):
        d=self.state()
        self.assertEqual(list(b.validate_status(d).values()),[22.,22.])
        for bad in (0.,float("nan"),60.,-1.):
            d=self.state()
            d[b.SENSOR_NAMES[0]]["temperature"]=bad
            with self.assertRaises(ValueError):b.validate_status(d)
    def test_reject_heater(self):
        d=self.state()
        d["heaters"]["available_heaters"]=["heater_bed"]
        with self.assertRaises(ValueError):b.validate_status(d)
    def test_reject_wrong_firmware(self):
        d=self.state()
        d["mcu"]["mcu_version"]="wrong"
        with self.assertRaises(ValueError):b.validate_status(d)
    def test_no_gcode(self):
        client=b.Client.__new__(b.Client)
        with self.assertRaises(ValueError):client.request("gcode/script",{"script":"M104 S100"})

if __name__=="__main__":
    unittest.main()
