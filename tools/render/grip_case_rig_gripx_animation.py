"""The case rig animation with GripX. Everything is in grip_case_rig_animation.py, with the same options.

  python tools/render/grip_case_rig_gripx_animation.py [-fps 12] [-quality low|medium|high] [-frames 1-60] [-out name]
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import grip_case_rig_animation as case_rig

SECONDS = case_rig.GripX.seconds               # for the render workflow

if __name__ == "__main__":
    case_rig.main(case_rig.GripX)
