"""Generate FJHH_SetlistLauncher.amxd (Ableton Live 12 Max for Live MIDI Effect).

Produces an unfrozen .amxd right next to fjhh_setlist_launcher.js with:
  - Push 2 Device Mode layout (Bank 1: Setlist controls, Bank 2: Sec 1-8, Bank 3: Sec 9-16)
  - Mac floating window subpatcher (8 song slots + 16 labeled section launch buttons)
  - Official LiveAPI only (no legacy Push 2 remote script required)
"""

import json
import struct
from pathlib import Path

M4L_DIR = Path(__file__).resolve().parent
OUTPUT_AMXD = M4L_DIR / "FJHH_SetlistLauncher.amxd"


class PatchBuilder:
    def __init__(self):
        self.boxes = []
        self.lines = []
        self._id_counter = 1

    def next_id(self):
        oid = f"obj-{self._id_counter}"
        self._id_counter += 1
        return oid

    def add_box(self, box_dict):
        if "id" not in box_dict:
            box_dict["id"] = self.next_id()
        self.boxes.append({"box": box_dict})
        return box_dict["id"]

    def connect(self, src_id, src_outlet, dst_id, dst_inlet):
        self.lines.append(
            {
                "patchline": {
                    "source": [src_id, src_outlet],
                    "destination": [dst_id, dst_inlet],
                }
            }
        )

    def newobj(self, text, rect, numinlets=1, numoutlets=1, outlettype=None, varname=None, extra=None):
        box = {
            "maxclass": "newobj",
            "text": text,
            "patching_rect": rect,
            "numinlets": numinlets,
            "numoutlets": numoutlets,
            "fontname": "Arial",
            "fontsize": 11.0,
        }
        if outlettype is not None:
            box["outlettype"] = outlettype
        if varname:
            box["varname"] = varname
        if extra:
            box.update(extra)
        return self.add_box(box)

    def message(self, text, rect):
        return self.add_box(
            {
                "maxclass": "message",
                "text": text,
                "patching_rect": rect,
                "numinlets": 2,
                "numoutlets": 1,
                "outlettype": [""],
                "fontname": "Arial",
                "fontsize": 11.0,
            }
        )

    def comment(self, text, patch_rect, pres_rect=None, fontsize=11.0, bold=False, textcolor=None, varname=None, extra=None):
        box = {
            "maxclass": "comment",
            "text": text,
            "patching_rect": patch_rect,
            "numinlets": 1,
            "numoutlets": 0,
            "fontname": "Arial Bold" if bold else "Arial",
            "fontsize": fontsize,
            "textcolor": textcolor or [0.92, 0.94, 0.97, 1.0],
        }
        if pres_rect is not None:
            box["presentation"] = 1
            box["presentation_rect"] = pres_rect
        if varname:
            box["varname"] = varname
        if extra:
            box.update(extra)
        return self.add_box(box)

    def panel(self, patch_rect, pres_rect, bgcolor, bordercolor=None, rounded=8, background=1, varname=None, extra=None):
        box = {
            "maxclass": "panel",
            "mode": 0,
            "background": background,
            "patching_rect": patch_rect,
            "presentation": 1,
            "presentation_rect": pres_rect,
            "numinlets": 1,
            "numoutlets": 0,
            "bgfillcolor": {
                "type": "color",
                "color": bgcolor,
                "color1": bgcolor,
                "color2": bgcolor,
                "angle": 270.0,
                "proportion": 0.5,
                "autogradient": 0,
            },
            "rounded": rounded,
            "border": 1 if bordercolor else 0,
        }
        if bordercolor:
            box["bordercolor"] = bordercolor
        if varname:
            box["varname"] = varname
        if extra:
            box.update(extra)
        return self.add_box(box)

    def live_menu(self, varname, shortname, enum_items, patch_rect, pres_rect=None):
        box = {
            "maxclass": "live.menu",
            "varname": varname,
            "patching_rect": patch_rect,
            "numinlets": 1,
            "numoutlets": 3,
            "outlettype": ["", "", "float"],
            "parameter_enable": 1,
            "saved_attribute_attributes": {
                "valueof": {
                    "parameter_enum": enum_items,
                    "parameter_linknames": 1,
                    "parameter_longname": varname,
                    "parameter_shortname": shortname,
                    "parameter_type": 2,
                    "parameter_mmax": max(1, len(enum_items) - 1),
                    "parameter_initial_enable": 0,
                }
            },
        }
        if pres_rect is not None:
            box["presentation"] = 1
            box["presentation_rect"] = pres_rect
        return self.add_box(box)

    def live_button(self, varname, shortname, text, patch_rect, pres_rect=None, active_bg=None):
        box = {
            "maxclass": "live.text",
            "mode": 1,
            "varname": varname,
            "text": text,
            "texton": text,
            "automation": "Off",
            "automationon": text,
            "patching_rect": patch_rect,
            "numinlets": 1,
            "numoutlets": 2,
            "outlettype": ["", ""],
            "parameter_enable": 1,
            "fontname": "Arial Bold",
            "fontsize": 10.5,
            "saved_attribute_attributes": {
                "valueof": {
                    "parameter_enum": ["Off", text],
                    "parameter_linknames": 1,
                    "parameter_longname": varname,
                    "parameter_shortname": shortname,
                    "parameter_type": 2,
                    "parameter_mmax": 1.0,
                    "parameter_initial_enable": 0,
                }
            },
        }
        if pres_rect is not None:
            box["presentation"] = 1
            box["presentation_rect"] = pres_rect
        if active_bg:
            box["bgoncolor"] = active_bg
            box["activebgcolor"] = active_bg
        return self.add_box(box)

    def textbutton(self, varname, text, patch_rect, pres_rect, bgcolor=None, textcolor=None, fontsize=11.5):
        box = {
            "maxclass": "textbutton",
            "mode": 0,
            "varname": varname,
            "text": text,
            "texton": text,
            "patching_rect": patch_rect,
            "presentation": 1,
            "presentation_rect": pres_rect,
            "numinlets": 1,
            "numoutlets": 3,
            "outlettype": ["", "", "int"],
            "fontname": "Arial Bold",
            "fontsize": fontsize,
            "rounded": 6.0,
            "bgcolor": bgcolor or [0.22, 0.24, 0.28, 1.0],
            "bgoncolor": [0.23, 0.51, 0.96, 1.0],
            "textcolor": textcolor or [0.96, 0.97, 0.98, 1.0],
            "textoncolor": [1.0, 1.0, 1.0, 1.0],
            "textovercolor": [1.0, 1.0, 1.0, 1.0],
            "align": 0,
            "truncate": 1,
        }
        return self.add_box(box)

    def umenu(self, varname, patch_rect, pres_rect):
        return self.add_box(
            {
                "maxclass": "umenu",
                "varname": varname,
                "items": ["-- Select Song --"],
                "patching_rect": patch_rect,
                "presentation": 1,
                "presentation_rect": pres_rect,
                "numinlets": 1,
                "numoutlets": 3,
                "outlettype": ["int", "", ""],
                "fontname": "Arial",
                "fontsize": 11.5,
                "bgcolor": [0.16, 0.18, 0.22, 1.0],
                "textcolor": [0.95, 0.96, 0.98, 1.0],
                "truncate": 1,
            }
        )


def build_floating_window_patcher():
    """Build the Mac Floating Window subpatcher (790 x 455 px in presentation mode)."""
    pb = PatchBuilder()

    # Window lifecycle control: floating window staying above Ableton Live
    inlet_id = pb.newobj("inlet", [20, 15, 25, 25], numinlets=0, numoutlets=1, outlettype=[""])
    lb_id = pb.newobj("loadbang", [65, 15, 58, 21], numinlets=1, numoutlets=1, outlettype=["bang"])
    win_msg = pb.message(
        "window flags float, window flags nogrow, window size 120 100 910 555, window exec",
        [65, 45, 415, 21],
    )
    tp_id = pb.newobj("thispatcher", [20, 78, 72, 21], numinlets=1, numoutlets=2, outlettype=["", ""])
    pb.connect(inlet_id, 0, tp_id, 0)
    pb.connect(lb_id, 0, win_msg, 0)
    pb.connect(win_msg, 0, tp_id, 0)

    # Header bar
    pb.comment(
        "No Song Selected — Pick Songs in Slots 1–8",
        [20, 115, 420, 26],
        pres_rect=[26, 22, 470, 30],
        fontsize=17.0,
        bold=True,
        textcolor=[0.98, 0.99, 1.0, 1.0],
        varname="win_title",
    )

    # Shared command sender inside floating window
    cmd_send = pb.newobj("s ---fjhh_cmd", [640, 115, 90, 21], numinlets=1, numoutlets=0, outlettype=[])

    # Top bar quick action buttons
    top_buttons = [
        ("win_prev_btn", "◀ Prev", "prev_sec", [508, 22, 76, 30], [0.22, 0.25, 0.31, 1.0]),
        ("win_next_btn", "Next ▶", "next_sec", [592, 22, 76, 30], [0.23, 0.51, 0.96, 1.0]),
        ("win_rescan_btn", "Rescan Set", "rescan", [676, 22, 88, 30], [0.22, 0.25, 0.31, 1.0]),
    ]
    for idx, (vname, label, cmd, prect, bg) in enumerate(top_buttons):
        b_id = pb.textbutton(vname, label, [460 + idx * 80, 15, 70, 22], prect, bgcolor=bg, fontsize=11.0)
        m_id = pb.message(cmd, [460 + idx * 80, 45, 65, 21])
        pb.connect(b_id, 0, m_id, 0)
        pb.connect(m_id, 0, cmd_send, 0)

    # Column headings
    pb.comment(
        "TONIGHT'S SETLIST (SLOTS 1–8)",
        [20, 150, 220, 18],
        pres_rect=[26, 84, 270, 18],
        fontsize=10.5,
        bold=True,
        textcolor=[0.58, 0.66, 0.78, 1.0],
    )
    pb.comment(
        "ACTIVE SONG SECTIONS (CLICK TO LAUNCH SCENE)",
        [260, 150, 320, 18],
        pres_rect=[338, 84, 420, 18],
        fontsize=10.5,
        bold=True,
        textcolor=[0.58, 0.66, 0.78, 1.0],
    )

    # Left Column: 8 Song Slots (button + dropdown)
    for i in range(8):
        py = 110 + i * 37
        btn_id = pb.textbutton(
            f"slot_btn_{i}",
            str(i + 1),
            [20, 185 + i * 32, 30, 24],
            [26, py, 34, 30],
            bgcolor=[0.18, 0.20, 0.25, 1.0],
            fontsize=12.0,
        )
        pick_msg = pb.message(f"pick_slot {i}", [60, 185 + i * 32, 70, 21])
        pb.connect(btn_id, 0, pick_msg, 0)
        pb.connect(pick_msg, 0, cmd_send, 0)

        menu_id = pb.umenu(
            f"slot_menu_{i}",
            [140, 185 + i * 32, 160, 22],
            [68, py + 4, 234, 22],
        )
        prep_id = pb.newobj(
            f"prepend set_slot {i}",
            [310, 185 + i * 32, 110, 21],
            numinlets=1,
            numoutlets=1,
            outlettype=[""],
        )
        pb.connect(menu_id, 0, prep_id, 0)
        pb.connect(prep_id, 0, cmd_send, 0)

    # Right Column: 16 Big Section Launch Buttons (2 columns x 8 rows)
    for i in range(16):
        col = i // 8
        row = i % 8
        px = 338 + col * 218
        py = 110 + row * 37
        # Flush-right status icon overlay (▶ playing / ⏳ queued); added BEFORE button because Max draws boxes front-to-back
        pb.comment(
            "",
            [572 + col * 140, 185 + row * 32, 22, 20],
            pres_rect=[px + 178, py + 5, 24, 20],
            fontsize=12.0,
            bold=True,
            textcolor=[0.98, 0.99, 1.0, 1.0],
            varname=f"sec_ico_{i}",
            extra={
                "ignoreclick": 1,
                "textjustification": 2,
                "bgcolor": [0.0, 0.0, 0.0, 0.0],
            },
        )
        sbtn_id = pb.textbutton(
            f"sec_btn_{i}",
            "—",
            [450 + col * 140, 185 + row * 32, 120, 24],
            [px, py, 208, 30],
            bgcolor=[0.13, 0.14, 0.17, 1.0],
            textcolor=[0.45, 0.48, 0.54, 1.0],
            fontsize=11.5,
        )
        # Session View selected-scene highlight ring: placed right AFTER button (behind button,
        # in front of background cards) so a crisp 3px white border frames the selected scene
        pb.panel(
            [448 + col * 140, 183 + row * 32, 124, 28],
            [px - 3, py - 3, 214, 36],
            [1.0, 1.0, 1.0, 1.0],
            rounded=8,
            background=0,
            varname=f"sec_ring_{i}",
            extra={"ignoreclick": 1, "hidden": 1},
        )
        fire_msg = pb.message(f"fire_sec {i}", [450 + col * 140, 455 + row * 22, 68, 21])
        pb.connect(sbtn_id, 0, fire_msg, 0)
        pb.connect(fire_msg, 0, cmd_send, 0)

    # Bottom status bar
    pb.comment(
        "Ready — click Rescan Set if you add or rename scenes.",
        [20, 470, 500, 18],
        pres_rect=[20, 426, 750, 20],
        fontsize=10.5,
        textcolor=[0.55, 0.60, 0.68, 1.0],
        varname="win_status",
    )

    # Background panels MUST be last in Max's front-to-back boxes list (inner cards before outer bg)
    pb.panel([70, 520, 40, 20], [14, 12, 762, 52], [0.13, 0.15, 0.20, 1.0], [0.24, 0.28, 0.36, 1.0], rounded=8)
    pb.panel([120, 520, 40, 20], [14, 74, 300, 344], [0.12, 0.14, 0.18, 1.0], [0.22, 0.25, 0.32, 1.0], rounded=8)
    pb.panel([170, 520, 40, 20], [326, 74, 450, 344], [0.12, 0.14, 0.18, 1.0], [0.22, 0.25, 0.32, 1.0], rounded=8)
    pb.panel([20, 520, 40, 20], [0, 0, 790, 455], [0.09, 0.10, 0.13, 1.0], rounded=0)

    return {
        "fileversion": 1,
        "appversion": {
            "major": 8,
            "minor": 6,
            "revision": 0,
            "architecture": "x64",
            "modernui": 1,
        },
        "classnamespace": "box",
        "rect": [120.0, 100.0, 790.0, 455.0],
        "bglocked": 0,
        "openinpresentation": 1,
        "default_fontsize": 11.0,
        "default_fontname": "Arial",
        "gridonopen": 1,
        "gridsize": [15.0, 15.0],
        "toolbarvisible": 0,
        "boxes": pb.boxes,
        "lines": pb.lines,
        "bgcolor": [0.09, 0.10, 0.13, 1.0],
        "editing_bgcolor": [0.16, 0.17, 0.20, 1.0],
    }


def build_main_patcher():
    """Build the top-level Max for Live MIDI Effect patcher."""
    pb = PatchBuilder()

    # 1. MIDI passthrough
    midi_in = pb.newobj("midiin", [18, 18, 45, 21], numinlets=1, numoutlets=1, outlettype=["int"])
    midi_out = pb.newobj("midiout", [18, 52, 52, 21], numinlets=1, numoutlets=0, outlettype=[])
    pb.connect(midi_in, 0, midi_out, 0)

    # 2. Command bus -> deferlow (main thread!) -> js fjhh_setlist_launcher.js
    cmd_send = pb.newobj("s ---fjhh_cmd", [240, 18, 90, 21], numinlets=1, numoutlets=0, outlettype=[])
    cmd_recv = pb.newobj("r ---fjhh_cmd", [18, 105, 88, 21], numinlets=0, numoutlets=1, outlettype=[""])
    defer_id = pb.newobj("deferlow", [18, 138, 56, 21], numinlets=1, numoutlets=1, outlettype=[""])
    js_id = pb.newobj(
        "js fjhh_setlist_launcher.js",
        [18, 172, 165, 21],
        numinlets=1,
        numoutlets=1,
        outlettype=[""],
        varname="launcher_js",
    )
    pb.connect(cmd_recv, 0, defer_id, 0)
    pb.connect(defer_id, 0, js_id, 0)

    # 3. Live API initialization hook (fires once LiveAPI is ready)
    thisdev = pb.newobj("live.thisdevice", [105, 18, 86, 21], numinlets=1, numoutlets=2, outlettype=["bang", "bang"])
    ready_msg = pb.message("ready", [105, 52, 42, 21])
    pb.connect(thisdev, 0, ready_msg, 0)
    pb.connect(ready_msg, 0, cmd_send, 0)

    # 4. Persistent setlist storage inside the .als file (official M4L.api.SaveString pattern:
    #    pattr with saved_object_attributes.parameter_enable=1, parameter_type=3 Blob,
    #    parameter_invisible=1 Stored Only, registered in patcher["parameters"])
    state_store_id = pb.newobj(
        "pattr saved_slots",
        [200, 172, 110, 21],
        numinlets=1,
        numoutlets=3,
        outlettype=["", "", ""],
        varname="saved_slots",
        extra={
            "restore": [""],
            "saved_object_attributes": {
                "parameter_enable": 1,
            },
            "saved_attribute_attributes": {
                "valueof": {
                    "parameter_longname": "saved_slots",
                    "parameter_shortname": "saved_slots",
                    "parameter_type": 3,
                    "parameter_invisible": 1,
                    "parameter_initial_enable": 0,
                    "parameter_linknames": 1,
                    "parameter_order": 0,
                }
            },
        },
    )
    restore_prep = pb.newobj("prepend restore_slots", [200, 200, 120, 21], numinlets=1, numoutlets=1, outlettype=[""])
    pb.connect(state_store_id, 0, restore_prep, 0)
    pb.connect(restore_prep, 0, cmd_send, 0)

    # 4b. live.banks object for Push 2 Device Mode (encoders + pressable top-row buttons)
    push_banks = pb.newobj(
        "live.banks",
        [330, 172, 68, 21],
        numinlets=1,
        numoutlets=1,
        outlettype=[""],
        varname="push_banks",
    )
    banks_prep = pb.newobj("prepend banks_reply", [330, 200, 118, 21], numinlets=1, numoutlets=1, outlettype=[""])
    pb.connect(push_banks, 0, banks_prep, 0)
    pb.connect(banks_prep, 0, cmd_send, 0)

    # 5. Floating window subpatcher + pcontrol
    pctrl = pb.newobj("pcontrol", [430, 105, 54, 21], numinlets=1, numoutlets=1, outlettype=[""])
    win_box_id = pb.add_box(
        {
            "maxclass": "newobj",
            "text": "p SetlistWindow",
            "varname": "win_subpatch",
            "patching_rect": [430, 138, 100, 21],
            "numinlets": 1,
            "numoutlets": 0,
            "outlettype": [],
            "fontname": "Arial",
            "fontsize": 11.0,
            "patcher": build_floating_window_patcher(),
            "saved_object_attributes": {
                "description": "",
                "digest": "",
                "globalpatchername": "",
                "tags": "",
            },
        }
    )
    pb.connect(pctrl, 0, win_box_id, 0)

    # 6. Compact Presentation UI readout (340 x 169 px)
    pb.comment(
        "FJHH SETLIST LAUNCHER",
        [18, 215, 180, 18],
        pres_rect=[10, 8, 210, 18],
        fontsize=11.0,
        bold=True,
        textcolor=[0.55, 0.72, 0.98, 1.0],
    )
    pb.comment(
        "(No song selected)",
        [210, 215, 220, 18],
        pres_rect=[10, 28, 320, 20],
        fontsize=11.5,
        bold=True,
        textcolor=[0.96, 0.97, 0.99, 1.0],
        varname="dev_readout",
    )
    pb.comment("Song (1–8)", [18, 238, 70, 16], pres_rect=[10, 52, 110, 15], fontsize=9.5, textcolor=[0.62, 0.66, 0.73, 1.0])
    pb.comment("Section", [120, 238, 70, 16], pres_rect=[132, 52, 120, 15], fontsize=9.5, textcolor=[0.62, 0.66, 0.73, 1.0])

    # =========================================================================
    # PUSH 2 BANK 1: Song, Section, Fire Sec, Prev Sec, Next Sec, Header, Window, Rescan
    # =========================================================================
    song_menu = pb.live_menu(
        "song_menu",
        "Song",
        [f"Song {i+1}" for i in range(8)],
        [18, 260, 110, 18],
        pres_rect=[10, 68, 114, 18],
    )
    prep_pick = pb.newobj("prepend pick_slot", [18, 288, 100, 21], numinlets=1, numoutlets=1, outlettype=[""])
    pb.connect(song_menu, 0, prep_pick, 0)
    pb.connect(prep_pick, 0, cmd_send, 0)

    sec_menu = pb.live_menu(
        "sec_menu",
        "Section",
        ["Header"] + [f"Sec {i:02d}" for i in range(1, 16)],
        [140, 260, 110, 18],
        pres_rect=[132, 68, 122, 18],
    )
    prep_sel = pb.newobj("prepend select_sec", [140, 288, 105, 21], numinlets=1, numoutlets=1, outlettype=[""])
    pb.connect(sec_menu, 0, prep_sel, 0)
    pb.connect(prep_sel, 0, cmd_send, 0)

    def wire_momentary_button(btn_id, btn_varname, cmd_text, x, y):
        """Trigger cmd_text only on 0->1 and schedule a 120ms momentary auto-reset to 0."""
        sel_id = pb.newobj("sel 1", [x, y, 38, 21], numinlets=2, numoutlets=2, outlettype=["bang", ""])
        cmd_msg = pb.message(cmd_text, [x, y + 26, 98, 21])
        rst_msg = pb.message(f"pulse_btn {btn_varname}", [x, y + 52, 118, 21])
        pb.connect(btn_id, 0, sel_id, 0)
        pb.connect(sel_id, 0, cmd_msg, 0)
        pb.connect(cmd_msg, 0, cmd_send, 0)
        pb.connect(sel_id, 0, rst_msg, 0)
        pb.connect(rst_msg, 0, cmd_send, 0)
        return sel_id

    fire_btn = pb.live_button("fire_sec_btn", "Fire Sec", "Fire Sec", [260, 260, 66, 20], pres_rect=[262, 66, 66, 22])
    wire_momentary_button(fire_btn, "fire_sec_btn", "fire_selected_sec", 260, 286)

    prev_song_btn = pb.live_button("prev_song_btn", "Prev Song", "Prev Song", [720, 325, 76, 20])
    wire_momentary_button(prev_song_btn, "prev_song_btn", "prev_song", 720, 352)

    next_song_btn = pb.live_button("next_song_btn", "Next Song", "Next Song", [850, 325, 76, 20])
    wire_momentary_button(next_song_btn, "next_song_btn", "next_song", 850, 352)

    prev_btn = pb.live_button("prev_sec_btn", "Prev Sec", "◀ Prev", [18, 325, 62, 20], pres_rect=[10, 98, 62, 26])
    wire_momentary_button(prev_btn, "prev_sec_btn", "prev_sec", 18, 352)

    next_btn = pb.live_button("next_sec_btn", "Next Sec", "Next ▶", [145, 325, 62, 20], pres_rect=[78, 98, 64, 26])
    wire_momentary_button(next_btn, "next_sec_btn", "next_sec", 145, 352)

    hdr_btn = pb.live_button("header_btn", "Header", "Header", [272, 325, 62, 20], pres_rect=[148, 98, 56, 26])
    wire_momentary_button(hdr_btn, "header_btn", "fire_header", 272, 352)

    win_btn = pb.live_button(
        "open_win_btn",
        "Window",
        "Open Window",
        [400, 325, 86, 20],
        pres_rect=[210, 98, 118, 26],
        active_bg=[0.23, 0.51, 0.96, 1.0],
    )
    win_sel = pb.newobj("sel 1", [400, 352, 38, 21], numinlets=2, numoutlets=2, outlettype=["bang", ""])
    open_msg = pb.message("open", [400, 378, 38, 21])
    win_rst = pb.message("pulse_btn open_win_btn", [446, 378, 130, 21])
    pb.connect(win_btn, 0, win_sel, 0)
    pb.connect(win_sel, 0, open_msg, 0)
    pb.connect(open_msg, 0, pctrl, 0)
    pb.connect(win_sel, 0, win_rst, 0)
    pb.connect(win_rst, 0, cmd_send, 0)

    rescan_btn = pb.live_button("rescan_btn", "Rescan", "Rescan Set", [590, 325, 76, 20], pres_rect=[10, 134, 90, 24])
    wire_momentary_button(rescan_btn, "rescan_btn", "rescan", 590, 352)

    pb.comment(
        "Push 2: Enc 1 = Song  |  Tab 1 = Song Name  |  Tab 2 = Sections",
        [110, 440, 310, 16],
        pres_rect=[108, 139, 224, 16],
        fontsize=8.5,
        textcolor=[0.52, 0.56, 0.64, 1.0],
    )

    # =========================================================================
    # PUSH 2 SECTION BUTTONS:
    # 1) 14 fallback positional buttons (Sec 01..Sec 14)
    # 2) Pre-named pool of the 42 most common FJHH section names (swapped into
    #    live.banks @buttons slots dynamically via `edit`/`new` so Push 2 shows
    #    real labels like Head, Solo, Form, Vamp, Bomp, Intro, Piano Solo, etc.)
    # =========================================================================
    dir_sec_ids = {}
    for i in range(1, 15):
        row = (i - 1) // 7
        col = (i - 1) % 7
        bx = 440 + col * 130
        by = 18 + row * 125
        vname = f"dir_sec_{i:02d}"
        sbtn = pb.live_button(vname, f"Sec {i:02d}", f"Sec {i:02d}", [bx, by, 54, 20])
        dir_sec_ids[i] = sbtn
        wire_momentary_button(sbtn, vname, f"fire_sec {i}", bx, by + 26)

    COMMON_SECTION_LABELS = [
        ("lbl_head", "Head"),
        ("lbl_solo", "Solo"),
        ("lbl_form", "Form"),
        ("lbl_vamp", "Vamp"),
        ("lbl_bomp", "Bomp"),
        ("lbl_intro", "Intro"),
        ("lbl_piano_solo", "Piano Solo"),
        ("lbl_melodica", "Melodica"),
        ("lbl_end", "End"),
        ("lbl_last_head", "Last Head"),
        ("lbl_chorus", "Chorus"),
        ("lbl_breakdown", "Breakdown"),
        ("lbl_verse", "Verse"),
        ("lbl_bass_solo", "Bass Solo"),
        ("lbl_pickup", "Pickup"),
        ("lbl_end_vamp", "End Vamp"),
        ("lbl_tag", "Tag"),
        ("lbl_coda", "Coda"),
        ("lbl_big_solo", "Big Solo"),
        ("lbl_big_intro", "Big Intro"),
        ("lbl_outro", "Outro"),
        ("lbl_bridge", "Bridge"),
        ("lbl_big_vamp", "Big Vamp"),
        ("lbl_break", "Break"),
        ("lbl_part_a", "Part A"),
        ("lbl_organ_solo", "Organ Solo"),
        ("lbl_small_solo", "Small Solo"),
        ("lbl_tag_end", "Tag End"),
        ("lbl_sax_solo", "Sax Solo"),
        ("lbl_sticks_solo", "Sticks Solo"),
        ("lbl_part_b", "Part B"),
        ("lbl_head_solo", "Head+Solo"),
        ("lbl_big_verse", "Big Verse"),
        ("lbl_walk_solo", "Walk Solo"),
        ("lbl_brushes", "Brushes"),
        ("lbl_drum_vamp", "Drum Vamp"),
        ("lbl_countoff", "Countoff"),
        ("lbl_big_chorus", "Big Chorus"),
        ("lbl_melody", "Melody"),
        ("lbl_vocals", "Vocals"),
        ("lbl_vamp_2", "Vamp 2"),
        ("lbl_form_2", "Form 2"),
    ]

    lbl_btn_ids = []
    for idx, (vname, shortname) in enumerate(COMMON_SECTION_LABELS):
        row = idx // 7
        col = idx % 7
        bx = 440 + col * 130
        by = 280 + row * 125
        lbtn = pb.live_button(vname, shortname, shortname, [bx, by, 76, 20])
        lbl_btn_ids.append((lbtn, vname, shortname))
        wire_momentary_button(lbtn, vname, f"fire_param {vname}", bx, by + 26)

    # Background panel MUST be last in Max's front-to-back boxes list
    pb.panel([18, 420, 40, 20], [2, 2, 336, 165], [0.11, 0.12, 0.15, 1.0], [0.22, 0.25, 0.31, 1.0], rounded=6)

    # Static parameter registry & Push 2 parameterbanks (loaded natively before JS runs)
    parameters_block = {
        state_store_id: ["saved_slots", "saved_slots", 0],
        song_menu: ["song_menu", "Song", 0],
        sec_menu: ["sec_menu", "Section", 0],
        fire_btn: ["fire_sec_btn", "Fire Sec", 0],
        prev_song_btn: ["prev_song_btn", "Prev Song", 0],
        next_song_btn: ["next_song_btn", "Next Song", 0],
        prev_btn: ["prev_sec_btn", "Prev Sec", 0],
        next_btn: ["next_sec_btn", "Next Sec", 0],
        hdr_btn: ["header_btn", "Header", 0],
        win_btn: ["open_win_btn", "Window", 0],
        rescan_btn: ["rescan_btn", "Rescan", 0],
        "parameterbanks": {
            "0": {
                "index": 0,
                "name": "Setlist",
                "parameters": [
                    "song_menu",
                    "-",
                    "-",
                    "-",
                    "-",
                    "-",
                    "-",
                    "-",
                ],
                "buttons": [
                    "-",
                    "prev_song_btn",
                    "next_song_btn",
                    "header_btn",
                    "prev_sec_btn",
                    "next_sec_btn",
                    "open_win_btn",
                    "rescan_btn",
                ],
            },
            "1": {
                "index": 1,
                "name": "Sec 1-7",
                "parameters": [
                    "song_menu",
                    "-",
                    "-",
                    "-",
                    "-",
                    "-",
                    "-",
                    "-",
                ],
                "buttons": [
                    "-",
                    "dir_sec_01",
                    "dir_sec_02",
                    "dir_sec_03",
                    "dir_sec_04",
                    "dir_sec_05",
                    "dir_sec_06",
                    "dir_sec_07",
                ],
            },
            "2": {
                "index": 2,
                "name": "Sec 8-14",
                "parameters": [
                    "song_menu",
                    "-",
                    "-",
                    "-",
                    "-",
                    "-",
                    "-",
                    "-",
                ],
                "buttons": [
                    "-",
                    "dir_sec_08",
                    "dir_sec_09",
                    "dir_sec_10",
                    "dir_sec_11",
                    "dir_sec_12",
                    "dir_sec_13",
                    "dir_sec_14",
                ],
            },
        },
        "inherited_shortname": 1,
    }
    for i in range(1, 15):
        parameters_block[dir_sec_ids[i]] = [f"dir_sec_{i:02d}", f"Sec {i:02d}", 1 if i <= 7 else 2]
    for lbtn, vname, shortname in lbl_btn_ids:
        parameters_block[lbtn] = [vname, shortname, 0]

    return {
        "patcher": {
            "fileversion": 1,
            "appversion": {
                "major": 8,
                "minor": 6,
                "revision": 0,
                "architecture": "x64",
                "modernui": 1,
            },
            "classnamespace": "box",
            "rect": [100.0, 100.0, 980.0, 480.0],
            "bglocked": 0,
            "openinpresentation": 1,
            "default_fontsize": 11.0,
            "default_fontname": "Arial",
            "gridonopen": 1,
            "gridsize": [15.0, 15.0],
            "devicewidth": 340.0,
            "boxes": pb.boxes,
            "lines": pb.lines,
            "parameters": parameters_block,
            "dependency_cache": [
                {
                    "name": "fjhh_setlist_launcher.js",
                    "bootpath": ".",
                    "type": "TEXT",
                    "implicit": 1,
                }
            ],
            "autosave": 0,
        }
    }


def write_amxd(patch_dict, output_path):
    """Wrap patch JSON in the standard 32-byte Ableton Max for Live MIDI Effect header."""
    json_bytes = (json.dumps(patch_dict, indent="\t", ensure_ascii=False) + "\n").encode("utf-8")
    header = (
        b"ampf"
        + struct.pack("<I", 4)
        + b"mmmm"  # MIDI effect
        + b"meta"
        + struct.pack("<I", 4)
        + struct.pack("<I", 0)  # unfrozen
        + b"ptch"
        + struct.pack("<I", len(json_bytes))
    )
    output_path.write_bytes(header + json_bytes)
    print(f"Wrote {output_path} ({len(header) + len(json_bytes)} bytes, JSON payload {len(json_bytes)} bytes)")


if __name__ == "__main__":
    patch = build_main_patcher()
    write_amxd(patch, OUTPUT_AMXD)
