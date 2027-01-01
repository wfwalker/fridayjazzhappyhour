# FJHH Setlist Launcher (Max for Live)

A Live-12-native Max for Live MIDI Effect for navigating a large Ableton Live Session View repertoire (~1,500+ scenes) from **Push 2 Device Mode** and a **macOS floating window**, using only the official `LiveAPI` (no `-Push2UseLegacyScript` flag required).

## Files

- `FJHH_SetlistLauncher.amxd` — Unfrozen Max for Live MIDI Effect device.
- `fjhh_setlist_launcher.js` — LiveAPI scene scanner, setlist state, Push 2 `live.banks` controller, and floating-window UI logic (must remain in the same folder as the `.amxd`).
- `build_amxd.py` — Python generator script that builds `FJHH_SetlistLauncher.amxd`.

## Setup in Ableton Live 12

1. Drag `FJHH_SetlistLauncher.amxd` onto any MIDI track (MIDI passes straight through).
2. The device automatically scans all scenes in your Live set, grouping song blocks separated by blank or bare-numeric separator scenes.
3. Click **Open Window** (on the device or Push 2) to assign up to **8 songs** for tonight's setlist. Your 8 chosen slots are saved inside the `.als` file (`pattr saved_slots`).
4. Click **Rescan Set** after adding, renaming, or recoloring scenes in Live.

## Push 2 Device Mode Layout

- **Encoder 1 (`Song`):** Select Slots `1–8` from any bank. Selecting a song automatically fires its silent Header scene (tempo/presets).
- **Bottom Bank Tab 1 (Active Song Name):** Dynamically shows the active song's name (e.g., `1:ALICE IN WON`).
  - Top-row momentary buttons: **Prev Song**, **Next Song** (skips empty slots), **Header**, **Prev Sec**, **Next Sec**, **Window**, **Rescan**.
- **Bottom Bank Tab 2 (`Sec 1–N`):** Momentary section buttons labeled with common section names (`Head`, `Solo`, `Form`, `Vamp`, `Bomp`, `Intro`, `Piano Solo`, `Melodica`, etc., falling back to `Sec XX`). Unused slots are hidden.
- **Bottom Bank Tab 3 (`Sec 8–N`):** Automatically appears only for songs with 8–14 sections and hides for shorter songs.

## macOS Floating Window

- Stays above Ableton Live with 8 quick-select song slots on the left and up to 16 section launch buttons on the right.
- Section buttons automatically mirror each scene's **Ableton Live color** (yellow = intro/vamp, green = head/form, blue = solo, red = endings/bomp, dark slate = silent header).
- Live playback & Session View sync via `LiveAPI` observers:
  - **`▶`** (flush right) highlights the currently playing section and advances automatically on **Scene/Clip Follow Actions** or direct clicks in Live.
  - **`⏳`** (flush right) indicates a quantized/queued upcoming section.
  - **White highlight ring** frames whichever scene is currently selected in Ableton's Session View (independent of which scene is playing).
  - Automatically clears the playing highlight when stopped via Push 2's **Play/Stop** or **Stop Clip** buttons.

## Rebuilding the `.amxd`

- Editing `fjhh_setlist_launcher.js` only requires reloading the device (or clicking **Rescan Set** if `autowatch` reloaded it).
- After editing `build_amxd.py`, regenerate the device and replace the instance in Live:

```bash
python3 m4l/build_amxd.py
```
