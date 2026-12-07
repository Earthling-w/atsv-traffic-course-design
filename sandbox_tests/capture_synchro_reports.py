import os
# -*- coding: utf-8 -*-
from pathlib import Path
LEGACY_ROOT = Path(os.environ.get("ATSV_LEGACY_ROOT", str(Path(__file__).resolve().parent.parent.parent)))

import sys, time
KIT = Path(__file__).resolve().parent.parent
STUDIO = LEGACY_ROOT / "Synchro" / "synchro11_universal_studio"
SCRIPTS = LEGACY_ROOT / "Synchro" / "scripts"
for p in (str(STUDIO), str(SCRIPTS)):
    if p not in sys.path: sys.path.insert(0, p)
import v34_syn_and_sim as v34
from src.core import win32_core
from src.drivers.synchro_driver import SynchroDriver
from PIL import ImageGrab
CFG=str(STUDIO/'config/default_platform_config.json'); ATLAS=str(STUDIO/'config/ui_atlas_normalized.json')
SYN=KIT/'projects/hxl_course_design_v1_00/synchro/Xifeng_Rd__Year_5_with_HXL__BASE.syn'
OUT=KIT/'sandbox_tests/synchro_reports_diag.png'
v34.kill(); time.sleep(1)
d=SynchroDriver(CFG,ATLAS); h=d.ensure_launched(); v34.activate(h)
win32_core.send_hotkey(win32_core.VK_CONTROL,ord('O'),settle=.9)
for _ in range(30):
    w=win32_core.find_windows(class_substr='#32770',visible_only=True)
    if w: break
    time.sleep(.3)
if w: win32_core.set_file_dialog_path(int(w[0]['hwnd']),str(SYN),confirm=True)
time.sleep(2); v34.activate(h)
d.locator.click_target(h,'synchro_ribbon_tabs','Reports',settle=.8)
ImageGrab.grab().save(str(OUT))
print(OUT)
