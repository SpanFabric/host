import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"tests"))
import admit
from fd_series import summarize

UUID = "1"*32


def fixture():
    # Parser fixture only. No driver execution.
    return "\n".join([
        "GPU0:", "deviceUUID = "+UUID, "deviceName = fixture", "driverName = fixture",
        "deviceID = 1", "vendorID = 2", "driverVersion = 2", "driverID = fixture",
        "deviceType = PHYSICAL_DEVICE_TYPE_VIRTUAL_GPU", "apiVersion = 1.3.0 (4206592)",
        "maxPushConstantsSize = 256", "queueProperties[0]:", "queueCount = 1",
        "queueFlags = QUEUE_GRAPHICS_BIT | QUEUE_COMPUTE_BIT", *[k+" = true" for k in admit.BITS],
        *[k+" : extension revision 1" for k in admit.EXTENSIONS]])


class HardwareAdmission(unittest.TestCase):
    def test_requirements(self):
        self.assertEqual((len(admit.BITS), len(admit.EXTENSIONS)), (48, 7))
        self.assertFalse(admit.inspect(fixture(), UUID)["blockers"])
        for name in admit.BITS + admit.EXTENSIONS:
            self.assertTrue(admit.inspect(fixture().replace("\n"+name+" ", "\nother "), UUID)["blockers"], name)

    def test_driver_and_queue(self):
        for a, b in [("VIRTUAL_GPU", "CPU"), ("driverName = fixture", "driverName = llvmpipe"),
                     ("1.3.0 (4206592)", "1.2.363 (4202859)"), ("4206592", "0"),
                     ("GRAPHICS", "COMPUTE"), ("queueCount = 1", "queueCount = 0"),
                     ("256", "128\ndescriptorHeap = true\nVK_EXT_descriptor_heap : extension revision 1")]:
            self.assertTrue(admit.inspect(fixture().replace(a, b), UUID)["blockers"], a)

    def test_combined_family(self):
        combined = "QUEUE_GRAPHICS_BIT | QUEUE_COMPUTE_BIT"
        for flags in ("QUEUE_GRAPHICS_BIT", "QUEUE_COMPUTE_BIT",
                      "QUEUE_GRAPHICS_BIT\nqueueProperties[1]:\nqueueCount = 1\nqueueFlags = QUEUE_COMPUTE_BIT"):
            self.assertEqual(admit.inspect(fixture().replace(combined, flags), UUID)["blockers"],
                             ["combined graphics/compute queue"])

    def test_same_device(self):
        for uuid in ("0"*32, "2"*32, "1"):
            with self.assertRaises(ValueError):
                admit.inspect(fixture(), uuid)
        with self.assertRaises(ValueError):
            admit.inspect(fixture()+"\n"+fixture(), UUID)
        other = fixture().replace(UUID, "2"*32)
        self.assertTrue(admit.inspect(fixture().replace("timelineSemaphore", "other")+"\n"+other, UUID)["blockers"])

    def test_core_extension_aliases(self):
        for value, blocked in [("true", False), ("false", True)]:
            data = fixture()+"\nbufferDeviceAddress = "+value
            self.assertEqual(bool(admit.inspect(data, UUID)["blockers"]), blocked)


class Lifetime(unittest.TestCase):
    def test_baseline_requires_identity(self):
        fds = "".join(f"fd\t{i}\t1\t2\t0\t0\t0\tfile{i}\n" for i in range(3))
        start = "pid\t1\nstep\t0\tinitial\nobserver\t3\n"+fds
        end = "step\t1\tend\nobserver\t3\n"+fds+"step\t1\tsettled\nobserver\t3\n"+fds
        self.assertTrue(summarize(start+end, 1)["returned_to_baseline"])
        self.assertFalse(summarize(start+end.replace("file2", "dxg"), 1)["returned_to_baseline"])
        with self.assertRaises(ValueError):
            summarize(start+end.replace("observer\t3", "observer\t2"), 1)
