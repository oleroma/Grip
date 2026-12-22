"""Tests for the pipeline's Python: python3 -m unittest discover -s .agents/py/tests"""

import sys
import unittest
from pathlib import Path, PurePosixPath, PureWindowsPath

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import core  # noqa: E402


class HookArgs(unittest.TestCase):
    def test_windows_paths_get_forward_slashes(self):
        # GyroPhone build 930: install got D:\dev\...\GyroPhoneCompanion.exe, its */GyroPhoneCompanion.exe
        # pattern matched nothing, and the companion wasn't installed.
        args = core.hook_args(["930", PureWindowsPath(r"D:\dev\GyroPhone\build\GyroPhoneCompanion.exe"),
                               PureWindowsPath(r"D:\dev\GyroPhone\build\gp-driver.zip")])
        self.assertEqual(args, ["930", "D:/dev/GyroPhone/build/GyroPhoneCompanion.exe", "D:/dev/GyroPhone/build/gp-driver.zip"])

    def test_other_args_stay_as_they_are(self):
        self.assertEqual(core.hook_args([PurePosixPath("/a/b.apk"), 12, "x\\y"]), ["/a/b.apk", "12", "x\\y"])


if __name__ == "__main__":
    unittest.main()
