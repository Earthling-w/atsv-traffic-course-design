---
name: synchro11-universal-operator
description: Resolution-, DPI-, and window-size-independent zero-human automation skill for Synchro 11 and SimTraffic 11 across ANY single intersection, arterial corridor, or 2D grid course design project.
---

# Synchro 11 & SimTraffic 11 Universal Zero-Human Operator Skill

## Core Principles (Mandatory)
1. **Zero Human Attendance**: Run the entire pipeline (`calibrate` -> `utdf_build` -> `synchro_run` -> `simtraffic_run` -> `parse_evaluate` -> `charts_and_docx`) continuously without pausing unless an unrecoverable error occurs.
2. **Resolution / DPI / Window-Size Independence**:
   - NEVER hardcode screen coordinates like `(725, 475)` or assume a `2560x1440` monitor or `1280x1392` window.
   - Always use `src/core/win32_core.py` (Per-Monitor DPI v2 + `GetClientRect`/`ClientToScreen`) and `src/core/adaptive_locator.py` (Tier 1 Win32 Control Tree -> Tier 2 Dynamic Window-Relative OCR -> Tier 3 Calibrated Normalized Ratio).
   - When operating on a new machine, monitor, DPI scale, or resized window, run `python -m src.core.auto_calibrator` ONCE to populate `config/ui_calibration_cache.json`.
3. **Offline Windows Safety Rules**:
   - **Zero `pyautogui`**: Only pure stdlib `ctypes` (`win32_core.py`) + Pillow + Tesseract OCR.
   - **Never send `Ctrl+A`** in Synchro 11 numeric cells (triggers `#32770 Save File As` deadlock). Always use `win32_core.safe_type_numeric()`.
   - **File Dialogs (`#32770`)**: Always use `win32_core.set_file_dialog_path()` (direct `WM_SETTEXT` into native Edit control), never blind mouse clicks.
   - **UTDF Format**: Strictly **UTF-8-BOM + pure CRLF (`\r\n`)**, validated by `utdf_studio.validate_utdf_file()`.
   - **Dual Native Export**: Export `Intersection (LVT)` + `HCM x` separately and merge. Route **Split Phasing** automatically to **HCM 2000**.
   - **Pretimed Switch**: UTDF `Control Type 0` imports as `Actuated-Coordinated`; call `synchro.set_pretimed_in_f5()` whenever Pretimed is required.
   - **Dual-Ring Split Shifting**: Always use `utdf_studio.shift_major_green_split()` to shift `MaxGreen` AND `Start/End/LocalStart` synchronously around the barrier.

## Standard Workflow for ANY New Course Design
1. **Verify Platform Health**:
   ```bash
   python tests/test_platform_suite.py
   ```
2. **Auto-Calibrate UI (Once per screen/window layout)**:
   ```bash
   python -m src.core.auto_calibrator
   ```
3. **Scaffold New Course Design Project**:
   ```bash
   python -m src.orchestrator.new_project --name <project_name> --template <intersection|arterial|grid>
   ```
4. **Customize `projects/<project_name>/manifest.json`** according to the user's course design brief (node spacings, volumes, lanes, turn bays, control types, optimization modes, SimTraffic seeds).
5. **Run Full Zero-Human Pipeline**:
   ```bash
   python -m src.orchestrator.project_runner --manifest projects/<project_name>/manifest.json
   ```
6. **Verify Outputs**:
   - Check `projects/<project_name>/output/<project_id>_summary.csv`
   - Check `projects/<project_name>/charts/scenario_comparison.png`
   - Check `projects/<project_name>/output/<project_id>_report.docx` (confirm size `< 4.4 MB`).

   - **Window Docking Safety**: NEVER move or resize non-Synchro apps (TRAE, Chrome, Edge, Explorer, Word). Only dock windows whose executable is in `aux_window_policy.allowed_process_names` (`synchro11.exe`, `simtraffic11.exe`, `3dviewer11.exe`).
   - **Browser Isolation Rule**: Whenever a browser is needed (for HTML reports, Synchro offline HTML help, or URLs), ALWAYS launch a brand-new browser window via `src/core/browser_helper.py` (`--new-window` / `-new-window`) — NEVER reuse or open a tab in the user's existing browser window.
   - **Process Cleanup**: Call `win32_core.kill_synchro_suite()` between batch runs to kill `SynchroHelper.exe` along with `Synchro11.exe`.
   - **SimTraffic Error Memo & Report Size**: Run `ErrorMemoWatcher` to close fullscreen `TfrmSimErrorMemoWnd`, and validate SimTraffic queuing `.txt` files at `>= 350 B` (real reports are ~840-881 B).
   - **UTDF Timing Boundary**: UTDF reliably sets Topology, Volumes, Lanes, Storage Bays, and Offsets; when locking a custom Cycle Length on multi-node corridors, use `SynchroDriver.set_cycle_and_verify()` with report read-back assertion.
