// FJHH Setlist Launcher — Live 12 Native Max for Live Controller
// Uses only official LiveAPI (no legacy Push 2 remote script required).
// Drives both Push 2 Device Mode (via live.menu + live.banks) and a Mac floating window.

autowatch = 1;
inlets = 1;
outlets = 1;

var NUM_SLOTS = 8;
var NUM_SECTIONS = 16;

// Common Ableton structural cues / dividers to ignore as standalone song starts
var CUE_BLOCKLIST = {
    "INTRO": true, "VERSE": true, "CHORUS": true, "LAST CHORUS": true,
    "HEAD": true, "LAST HEAD": true, "BREAK": true, "PICKUP": true,
    "BOMP": true, "VCV OFF": true, "MELODICER": true, "OUTRO": true,
    "SOLO": true, "VAMP": true, "TAG": true, "TAG ENDING": true,
    "ENDING": true, "END": true, "BRIDGE": true, "FORM": true,
    "DRUMS": true, "STOP": true, "RESET": true, "READY": true,
    "XMAS TUNES": true
};

// All song blocks scanned from the Live set:
// [{ name, tempo, startIndex, scenes: [{ index, id, name }] }]
var allSongs = [];
var songsByUpper = {};

// The 8 chosen songs for tonight's set (stores song names, "" if unassigned)
var slotSongNames = ["", "", "", "", "", "", "", ""];
var lastPersistedStr = "";

var activeSlot = 0;       // 0..7
var activeSong = null;    // reference into allSongs
var activeSecIdx = -1;    // 0..15 within activeSong.scenes (-1 when stopped)
var selectedSecIdx = -1;  // 0..15 matching live_set view selected_scene (-1 if outside active song)
var queuedSecIdx = -1;    // 0..15 if a scene is currently quantized/triggered waiting to launch
var activeSecPlaying = false; // true once Live confirms a track is playing activeSecIdx
var initialized = false;
var suppressMenuEvents = false;

// LiveAPI observers for tracking Follow Actions, transport stop, selected scene & manual launches
var transportObserver = null;
var selectedSceneObserver = null;
var isTransportPlaying = false;
var lastSelectedSceneId = "";
var trackObservers = [];
var trackLastSlot = [];
var sceneObservers = [];
var stopCheckTask = null;
var settingUpObservers = false;

// Colors (RGBA 0..1)
var COL_BG_DEFAULT = [0.22, 0.24, 0.28, 1.0];
var COL_BG_ACTIVE = [0.23, 0.51, 0.96, 1.0];
var COL_BG_HEADER = [0.26, 0.30, 0.36, 1.0];
var COL_BG_EMPTY = [0.13, 0.14, 0.17, 1.0];
var COL_TXT_LIGHT = [0.98, 0.99, 1.0, 1.0];
var COL_TXT_DARK = [0.06, 0.07, 0.09, 1.0];
var COL_TXT_DIM = [0.45, 0.48, 0.54, 1.0];
var COL_RING_ON = [1.0, 1.0, 1.0, 1.0];
var COL_RING_OFF = [0.0, 0.0, 0.0, 0.0];

// Fallback RGBs (matching Bill's Ableton scheme) if a scene has no Ableton color set
var FALLBACK_RGB_YELLOW = [0.92, 0.80, 0.16]; // Intro / Vamp / Pickup
var FALLBACK_RGB_GREEN  = [0.22, 0.72, 0.34]; // Head / Form / Verse / Chorus
var FALLBACK_RGB_BLUE   = [0.20, 0.56, 0.94]; // Solo / Breakdown
var FALLBACK_RGB_RED    = [0.86, 0.24, 0.24]; // Bomp / End / Last Head / Tag / Coda
var FALLBACK_RGB_HEADER = [0.26, 0.30, 0.36]; // Silent Song Header
var FALLBACK_RGB_OTHER  = [0.28, 0.31, 0.36];

function rgbFromAbletonInt(colorInt) {
    var c = parseInt(colorInt, 10);
    if (isNaN(c) || c <= 0) return null;
    return [
        ((c >> 16) & 255) / 255.0,
        ((c >> 8) & 255) / 255.0,
        (c & 255) / 255.0
    ];
}

function fallbackRgbForSection(name, isHeader) {
    if (isHeader) return FALLBACK_RGB_HEADER;
    var n = String(name || "").toLowerCase();
    // Order matters: "last head" & "end vamp" are endings (red) in Bill's set
    if (n.indexOf("bomp") !== -1 || n.indexOf("end") !== -1 || n.indexOf("last head") !== -1 ||
        n.indexOf("tag") !== -1 || n.indexOf("coda") !== -1 || n.indexOf("outro") !== -1) {
        return FALLBACK_RGB_RED;
    }
    if (n.indexOf("solo") !== -1 || n.indexOf("breakdown") !== -1 || n.indexOf("piano") !== -1 ||
        n.indexOf("melodica") !== -1 || n.indexOf("organ") !== -1 || n.indexOf("bass") !== -1 ||
        n.indexOf("sax") !== -1 || n.indexOf("sticks") !== -1 || n.indexOf("brush") !== -1) {
        return FALLBACK_RGB_BLUE;
    }
    if (n.indexOf("intro") !== -1 || n.indexOf("vamp") !== -1 ||
        n.indexOf("pickup") !== -1 || n.indexOf("countoff") !== -1) {
        return FALLBACK_RGB_YELLOW;
    }
    if (n.indexOf("head") !== -1 || n.indexOf("form") !== -1 || n.indexOf("verse") !== -1 ||
        n.indexOf("chorus") !== -1 || n.indexOf("bridge") !== -1 || n.indexOf("part ") !== -1 ||
        n.indexOf("melody") !== -1) {
        return FALLBACK_RGB_GREEN;
    }
    return FALLBACK_RGB_OTHER;
}

function getSectionBaseRgb(sc, isHeader) {
    // Use the scene's actual Ableton Live color whenever it has a non-neutral color set
    if (!isHeader && sc.colorIndex >= 0 && sc.colorIndex !== 69 && sc.colorRgb) {
        return sc.colorRgb;
    }
    if (isHeader && sc.colorIndex >= 0 && sc.colorIndex !== 69 && sc.colorRgb) {
        return sc.colorRgb;
    }
    return fallbackRgbForSection(sc.name, isHeader);
}

function shadeButtonRgba(rgb, isActive) {
    if (isActive) {
        // Vivid highlighted lift so the active section stands out while keeping its color
        return [
            Math.min(1.0, rgb[0] * 0.85 + 0.15),
            Math.min(1.0, rgb[1] * 0.85 + 0.15),
            Math.min(1.0, rgb[2] * 0.85 + 0.15),
            1.0
        ];
    }
    // Slightly deeper shade when inactive so the active button pops
    return [
        rgb[0] * 0.68 + 0.03,
        rgb[1] * 0.68 + 0.03,
        rgb[2] * 0.68 + 0.03,
        1.0
    ];
}

function contrastTextColor(rgba) {
    var lum = 0.299 * rgba[0] + 0.587 * rgba[1] + 0.114 * rgba[2];
    return (lum > 0.52) ? COL_TXT_DARK : COL_TXT_LIGHT;
}

function getWinPatcher() {
    var box = this.patcher.getnamed("win_subpatch");
    if (!box) return null;
    return box.subpatcher();
}

function getObj(name, inWin) {
    var p = inWin ? getWinPatcher() : this.patcher;
    if (!p) return null;
    return p.getnamed(name);
}

function isSeparatorScene(name) {
    if (!name) return true;
    var trimmed = name.replace(/^\s+|\s+$/g, "");
    if (trimmed.length === 0) return true;
    // Bare numbers (e.g. "6", "13", "15", "22") act as separators in the FJHH set
    if (/^\d+$/.test(trimmed)) return true;
    return false;
}

function isCueOnly(name) {
    var upper = name.replace(/^\s+|\s+$/g, "").toUpperCase();
    if (upper.length <= 1) return true;
    if (CUE_BLOCKLIST[upper]) return true;
    if (/^[A-Z]\s+\d+$/.test(upper)) return true;
    return false;
}

function sanitizeMenuLabel(str) {
    if (!str) return "-";
    // Keep labels tidy and free of quotes/commas that confuse umenu / _parameter_range
    return String(str).replace(/[",]/g, "").replace(/\s+/g, " ").replace(/^\s+|\s+$/g, "") || "-";
}

function shortLabel(str, maxLen) {
    var clean = sanitizeMenuLabel(str);
    if (clean.length <= maxLen) return clean;
    return clean.substring(0, maxLen);
}

function ready() {
    initialized = true;
    loadSavedSlots();
    rescan();
    // Sync true live.banks count in case the .als saved fewer/more banks
    var banks = getObj("push_banks", false);
    if (banks) {
        banks.message("getcount");
    }
}

var currentBankCount = 3;   // Static parameterbanks starts with 3 banks (0, 1, 2)
var paramToSecIdx = {};     // Maps assigned lbl_* parameter varnames -> current section index (1..14)

// Exact normalized section name -> pre-named live.text parameter varname
var EXACT_LABEL_MAP = {
    "head": "lbl_head",
    "head 1": "lbl_head",
    "head a": "lbl_head",
    "solo": "lbl_solo",
    "solo 1": "lbl_solo",
    "form": "lbl_form",
    "form 1": "lbl_form",
    "vamp": "lbl_vamp",
    "vamp 1": "lbl_vamp",
    "bomp": "lbl_bomp",
    "intro": "lbl_intro",
    "intro 1": "lbl_intro",
    "piano solo": "lbl_piano_solo",
    "pno solo": "lbl_piano_solo",
    "piano": "lbl_piano_solo",
    "melodica solo": "lbl_melodica",
    "melodica": "lbl_melodica",
    "end": "lbl_end",
    "ending": "lbl_end",
    "basie ending": "lbl_end",
    "last head": "lbl_last_head",
    "head out": "lbl_last_head",
    "head b": "lbl_last_head",
    "chorus": "lbl_chorus",
    "last chorus": "lbl_chorus",
    "breakdown": "lbl_breakdown",
    "verse": "lbl_verse",
    "verse 1": "lbl_verse",
    "bass solo": "lbl_bass_solo",
    "bass": "lbl_bass_solo",
    "pickup": "lbl_pickup",
    "pick up": "lbl_pickup",
    "end vamp": "lbl_end_vamp",
    "outro vamp": "lbl_end_vamp",
    "tag": "lbl_tag",
    "coda": "lbl_coda",
    "big solo": "lbl_big_solo",
    "big intro": "lbl_big_intro",
    "outro": "lbl_outro",
    "bridge": "lbl_bridge",
    "big vamp": "lbl_big_vamp",
    "break": "lbl_break",
    "drum break": "lbl_break",
    "part a": "lbl_part_a",
    "a": "lbl_part_a",
    "a section": "lbl_part_a",
    "organ solo": "lbl_organ_solo",
    "organ": "lbl_organ_solo",
    "small solo": "lbl_small_solo",
    "tag end": "lbl_tag_end",
    "tag ending": "lbl_tag_end",
    "sax solo": "lbl_sax_solo",
    "sax": "lbl_sax_solo",
    "horn solo": "lbl_sax_solo",
    "sticks solo": "lbl_sticks_solo",
    "sticks": "lbl_sticks_solo",
    "part b": "lbl_part_b",
    "b": "lbl_part_b",
    "b section": "lbl_part_b",
    "part b short": "lbl_part_b",
    "part b long": "lbl_part_b",
    "head and solo": "lbl_head_solo",
    "head + solo": "lbl_head_solo",
    "head/solo": "lbl_head_solo",
    "big verse": "lbl_big_verse",
    "walking solo": "lbl_walk_solo",
    "walk solo": "lbl_walk_solo",
    "brushes solo": "lbl_brushes",
    "brushes": "lbl_brushes",
    "drum vamp": "lbl_drum_vamp",
    "drums": "lbl_drum_vamp",
    "drum solo": "lbl_drum_vamp",
    "countoff": "lbl_countoff",
    "count off": "lbl_countoff",
    "big chorus": "lbl_big_chorus",
    "melody": "lbl_melody",
    "theme": "lbl_melody",
    "vocals": "lbl_vocals",
    "vocals 1": "lbl_vocals",
    "vocal": "lbl_vocals",
    "vamp 2": "lbl_vamp_2",
    "form 2": "lbl_form_2"
};

// Ordered keyword fallbacks for compound names like "Eb Bomp" or "33 Form + Solo"
var KEYWORD_LABEL_RULES = [
    ["melodica", "lbl_melodica"],
    ["piano", "lbl_piano_solo"],
    ["organ", "lbl_organ_solo"],
    ["bass", "lbl_bass_solo"],
    ["sax", "lbl_sax_solo"],
    ["sticks", "lbl_sticks_solo"],
    ["brush", "lbl_brushes"],
    ["walk", "lbl_walk_solo"],
    ["vocal", "lbl_vocals"],
    ["tag end", "lbl_tag_end"],
    ["tag", "lbl_tag"],
    ["bomp", "lbl_bomp"],
    ["breakdown", "lbl_breakdown"],
    ["countoff", "lbl_countoff"],
    ["pickup", "lbl_pickup"],
    ["coda", "lbl_coda"],
    ["outro", "lbl_outro"],
    ["end vamp", "lbl_end_vamp"],
    ["drum vamp", "lbl_drum_vamp"],
    ["big vamp", "lbl_big_vamp"],
    ["big solo", "lbl_big_solo"],
    ["small solo", "lbl_small_solo"],
    ["big intro", "lbl_big_intro"],
    ["big verse", "lbl_big_verse"],
    ["big chorus", "lbl_big_chorus"],
    ["last head", "lbl_last_head"],
    ["bridge", "lbl_bridge"],
    ["chorus", "lbl_chorus"],
    ["verse", "lbl_verse"],
    ["intro", "lbl_intro"],
    ["break", "lbl_break"],
    ["vamp", "lbl_vamp"],
    ["vamp", "lbl_vamp_2"],
    ["form", "lbl_form"],
    ["form", "lbl_form_2"],
    ["head", "lbl_head"],
    ["head", "lbl_last_head"],
    ["solo", "lbl_solo"],
    ["melody", "lbl_melody"],
    ["end", "lbl_end"]
];

function pad2(n) {
    return (n < 10) ? ("0" + n) : String(n);
}

function resolveSectionParam(sceneName, secIdx, usedParams) {
    var norm = String(sceneName || "").toLowerCase().replace(/\s+/g, " ").replace(/^\s+|\s+$/g, "");
    var exact = EXACT_LABEL_MAP[norm];
    if (exact && !usedParams[exact]) {
        usedParams[exact] = true;
        return exact;
    }
    for (var i = 0; i < KEYWORD_LABEL_RULES.length; i++) {
        var kw = KEYWORD_LABEL_RULES[i][0];
        var cand = KEYWORD_LABEL_RULES[i][1];
        if (norm.indexOf(kw) !== -1 && !usedParams[cand]) {
            usedParams[cand] = true;
            return cand;
        }
    }
    var fallback = "dir_sec_" + pad2(secIdx);
    usedParams[fallback] = true;
    return fallback;
}

function banks_reply() {
    var args = arrayfromargs(arguments);
    if (args.length >= 2 && args[0] === "count") {
        var cnt = parseInt(args[1], 10);
        if (!isNaN(cnt)) {
            currentBankCount = cnt;
            var banks = getObj("push_banks", false);
            if (banks) {
                while (currentBankCount > 3) {
                    banks.message("delete", currentBankCount - 1);
                    currentBankCount--;
                }
            }
            updatePushBankLabels();
        }
    }
}

function editPushBank(banks, bankIdx, bankName, btns) {
    banks.message(
        "edit", bankIdx, bankName,
        0, "song_menu", 1, "-", 2, "-", 3, "-", 4, "-", 5, "-", 6, "-", 7, "-",
        "@buttons",
        0, "-", 1, btns[0], 2, btns[1], 3, btns[2], 4, btns[3], 5, btns[4], 6, btns[5], 7, btns[6]
    );
}

function newPushBank(banks, bankIdx, bankName, btns) {
    banks.message(
        "new", bankIdx, bankName,
        "song_menu", "-", "-", "-", "-", "-", "-", "-",
        "@buttons",
        "-", btns[0], btns[1], btns[2], btns[3], btns[4], btns[5], btns[6]
    );
}

function updatePushBankLabels() {
    var banks = getObj("push_banks", false);
    if (!banks) return;

    var scenes = activeSong ? activeSong.scenes : [];
    // Non-header sections are scenes[1 .. scenes.length - 1], capped at 14
    var numSecs = Math.max(0, Math.min(scenes.length - 1, 14));

    paramToSecIdx = {};
    var usedParams = {};
    var bank0Btns = [
        "prev_song_btn",
        "next_song_btn",
        "header_btn",
        "prev_sec_btn",
        "next_sec_btn",
        "open_win_btn",
        "rescan_btn"
    ];
    var bank1Btns = ["-", "-", "-", "-", "-", "-", "-"];
    var bank2Btns = ["-", "-", "-", "-", "-", "-", "-"];

    for (var s = 1; s <= numSecs; s++) {
        var pName = resolveSectionParam(scenes[s].name, s, usedParams);
        paramToSecIdx[pName] = s;
        if (s <= 7) {
            bank1Btns[s - 1] = pName;
        } else {
            bank2Btns[s - 8] = pName;
        }
    }

    var bank0Name = activeSong
        ? ((activeSlot + 1) + ":" + shortLabel(activeSong.name, 12))
        : "Setlist";
    var bank1Count = Math.min(numSecs, 7);
    var bank1Name = (bank1Count > 0) ? ("Sec 1-" + bank1Count) : "Sections";

    try {
        // Bank 0: dynamically displays the active song's real name on the bottom Push 2 tab!
        editPushBank(banks, 0, bank0Name, bank0Btns);

        // Bank 1: only show active section buttons; unused slots get "-" (hidden on Push 2)
        if (currentBankCount >= 2) {
            editPushBank(banks, 1, bank1Name, bank1Btns);
        } else {
            newPushBank(banks, 1, bank1Name, bank1Btns);
            currentBankCount = 2;
        }

        // Bank 2: show ONLY for songs with > 7 sections; delete it otherwise!
        if (numSecs > 7) {
            var bank2Name = "Sec 8-" + numSecs;
            if (currentBankCount >= 3) {
                editPushBank(banks, 2, bank2Name, bank2Btns);
            } else {
                newPushBank(banks, 2, bank2Name, bank2Btns);
                currentBankCount = 3;
            }
        } else {
            while (currentBankCount > 2) {
                banks.message("delete", currentBankCount - 1);
                currentBankCount--;
            }
        }
    } catch (e) {
        post("FJHH SetlistLauncher: live.banks update error: " + e + "\n");
    }
}

function fire_param(varname) {
    var key = String(varname);
    if (paramToSecIdx.hasOwnProperty(key)) {
        fire_sec(paramToSecIdx[key]);
    }
}

function pulse_btn(varname) {
    // Auto-reset a Push 2 toggle button back to 0 after 120ms so it behaves as a momentary switch
    var btn = getObj(String(varname), false);
    if (!btn) return;
    if (typeof Task !== "undefined") {
        var t = new Task(function (targetBtn) {
            try {
                targetBtn.message(0);
            } catch (e) {}
        }, this, btn);
        t.schedule(120);
    } else {
        btn.message(0);
    }
}

function getStateStore() {
    return getObj("saved_slots", false) || getObj("state_store", false);
}

function encodeSlotsString(slots) {
    var parts = [];
    for (var i = 0; i < NUM_SLOTS; i++) {
        parts.push(encodeURIComponent(slots[i] ? String(slots[i]) : ""));
    }
    return "v1|" + parts.join("|");
}

function decodeSlotsString(raw) {
    if (raw === null || raw === undefined) return null;
    var str = "";
    if (typeof raw === "string") {
        str = raw;
    } else if (raw.length !== undefined) {
        str = Array.prototype.slice.call(raw).join(" ");
    } else {
        str = String(raw);
    }
    str = str.replace(/^text\s+/, "").replace(/^\s+|\s+$/g, "");
    if (!str || str === "0" || str === "0." || str === "0.0") return null;

    if (str.indexOf("v1|") === 0) {
        var parts = str.substring(3).split("|");
        var out = [];
        for (var i = 0; i < NUM_SLOTS; i++) {
            var token = (i < parts.length) ? parts[i] : "";
            try {
                out.push(token ? decodeURIComponent(token) : "");
            } catch (e) {
                out.push(token);
            }
        }
        return out;
    }

    // Backwards compatibility for JSON array format
    try {
        var parsed = JSON.parse(str);
        if (parsed && parsed.length) {
            var arr = [];
            for (var j = 0; j < NUM_SLOTS; j++) {
                arr.push(parsed[j] ? String(parsed[j]) : "");
            }
            return arr;
        }
    } catch (e2) {}
    return null;
}

function applyRestoredSlots(decoded, refreshUI) {
    if (!decoded) return false;
    var changed = false;
    for (var i = 0; i < NUM_SLOTS; i++) {
        if (slotSongNames[i] !== decoded[i]) {
            slotSongNames[i] = decoded[i];
            changed = true;
        }
    }
    lastPersistedStr = encodeSlotsString(slotSongNames);
    if (refreshUI && allSongs.length > 0) {
        populateSlotMenus();
        updateDeviceSongMenu();
        refreshActiveSongFromSlot(false);
        updateStatusLabel("Restored saved setlist (" + allSongs.length + " songs in set)");
    }
    return changed;
}

function restore_slots() {
    // Called automatically when Ableton restores pattr saved_slots from the .als file
    var args = arrayfromargs(arguments);
    var joined = args.join(" ");
    if (!joined || joined === lastPersistedStr) return;
    var decoded = decodeSlotsString(joined);
    if (decoded) {
        applyRestoredSlots(decoded, true);
    }
}

function loadSavedSlots() {
    var store = getStateStore();
    if (!store) return;
    try {
        var raw = store.getvalueof();
        var decoded = decodeSlotsString(raw);
        if (decoded) {
            applyRestoredSlots(decoded, false);
        }
    } catch (e) {
        // Ignore empty or uninitialized state
    }
}

function persistSlots() {
    var store = getStateStore();
    if (!store) return;
    try {
        var serialized = encodeSlotsString(slotSongNames);
        lastPersistedStr = serialized;
        store.message(serialized);
    } catch (e) {
        post("FJHH SetlistLauncher: could not persist slots: " + e + "\n");
    }
}

function rescan() {
    if (!initialized) initialized = true;

    var songApi;
    try {
        songApi = new LiveAPI("live_set");
    } catch (e) {
        post("FJHH SetlistLauncher: LiveAPI not ready yet.\n");
        return;
    }

    var sceneCount = songApi.getcount("scenes");
    var blocks = [];
    var currentBlock = null;

    var sceneApi = new LiveAPI("live_set");
    for (var i = 0; i < sceneCount; i++) {
        sceneApi.path = "live_set scenes " + i;
        var rawName = "";
        try {
            var nameArr = sceneApi.get("name");
            rawName = (nameArr && nameArr.length > 0) ? String(nameArr[0]) : "";
        } catch (e) {
            rawName = "";
        }
        var trimmed = rawName.replace(/^\s+|\s+$/g, "");

        if (isSeparatorScene(trimmed)) {
            if (currentBlock && currentBlock.scenes.length > 0) {
                blocks.push(currentBlock);
            }
            currentBlock = null;
        } else {
            var sceneId = sceneApi.id;
            if (!currentBlock) {
                var tempoStr = "";
                try {
                    var tArr = sceneApi.get("tempo");
                    if (tArr && tArr.length > 0 && Number(tArr[0]) > 0) {
                        var tVal = Number(tArr[0]);
                        tempoStr = (Math.floor(tVal) === tVal) ? String(tVal) : tVal.toFixed(1);
                    }
                } catch (e) {
                    tempoStr = "";
                }
                currentBlock = {
                    name: trimmed,
                    tempo: tempoStr,
                    startIndex: i,
                    scenes: []
                };
            }
            var sceneColorIdx = -1;
            var sceneColorRgb = null;
            try {
                var ciArr = sceneApi.get("color_index");
                if (ciArr && ciArr.length > 0) {
                    sceneColorIdx = parseInt(ciArr[0], 10);
                }
            } catch (e) {
                sceneColorIdx = -1;
            }
            try {
                var colArr = sceneApi.get("color");
                if (colArr && colArr.length > 0) {
                    sceneColorRgb = rgbFromAbletonInt(colArr[0]);
                }
            } catch (e) {
                sceneColorRgb = null;
            }
            currentBlock.scenes.push({
                index: i,
                id: sceneId,
                name: trimmed,
                colorIndex: sceneColorIdx,
                colorRgb: sceneColorRgb
            });
        }
    }
    if (currentBlock && currentBlock.scenes.length > 0) {
        blocks.push(currentBlock);
    }

    // Keep valid song blocks (filter out pure divider headers like "XMAS TUNES" with 1 scene)
    allSongs = [];
    songsByUpper = {};
    for (var b = 0; b < blocks.length; b++) {
        var blk = blocks[b];
        if (blk.scenes.length === 1 && isCueOnly(blk.name)) {
            continue;
        }
        allSongs.push(blk);
    }

    // Sort alphabetically for easy picking in the dropdowns
    allSongs.sort(function (a, b) {
        var au = a.name.toUpperCase();
        var bu = b.name.toUpperCase();
        if (au < bu) return -1;
        if (au > bu) return 1;
        return a.startIndex - b.startIndex;
    });

    for (var k = 0; k < allSongs.length; k++) {
        var key = allSongs[k].name.toUpperCase();
        if (!songsByUpper[key]) {
            songsByUpper[key] = allSongs[k];
        }
    }

    post("FJHH SetlistLauncher: scanned " + sceneCount + " scenes -> " + allSongs.length + " songs.\n");

    setupTrackObservers();
    populateSlotMenus();
    updateDeviceSongMenu();
    refreshActiveSongFromSlot(false);
    updateStatusLabel("Scanned " + allSongs.length + " songs (" + sceneCount + " scenes)");
}

function clearTrackObservers() {
    if (transportObserver) {
        try { transportObserver.property = ""; } catch (e) {}
        transportObserver = null;
    }
    if (selectedSceneObserver) {
        try { selectedSceneObserver.property = ""; } catch (e) {}
        selectedSceneObserver = null;
    }
    for (var i = 0; i < trackObservers.length; i++) {
        try { trackObservers[i].property = ""; } catch (e) {}
    }
    trackObservers = [];
    trackLastSlot = [];
}

function resolveSelectedSceneId(sceneIdStr) {
    lastSelectedSceneId = sceneIdStr ? String(sceneIdStr) : "";
    var newIdx = -1;
    if (activeSong && activeSong.scenes && lastSelectedSceneId) {
        var scenes = activeSong.scenes;
        var limit = Math.min(scenes.length, NUM_SECTIONS);
        for (var k = 0; k < limit; k++) {
            if (String(scenes[k].id) === lastSelectedSceneId) {
                newIdx = k;
                break;
            }
        }
    }
    return newIdx;
}

function syncSelectedSceneFromLive() {
    try {
        var viewApi = new LiveAPI("live_set view");
        var sel = viewApi.get("selected_scene");
        if (sel && sel.length >= 2 && sel[0] === "id") {
            selectedSecIdx = resolveSelectedSceneId(sel[1]);
            return;
        }
    } catch (e) {}
    selectedSecIdx = resolveSelectedSceneId(lastSelectedSceneId);
}

function onSelectedSceneChanged(sceneId) {
    var nextIdx = resolveSelectedSceneId(sceneId);
    if (settingUpObservers || !initialized) {
        selectedSecIdx = nextIdx;
        return;
    }
    if (nextIdx !== selectedSecIdx) {
        selectedSecIdx = nextIdx;
        updateWindowUI();
    }
}

function clearSceneObservers() {
    for (var i = 0; i < sceneObservers.length; i++) {
        try { sceneObservers[i].property = ""; } catch (e) {}
    }
    sceneObservers = [];
}

function cancelPendingStopCheck() {
    if (stopCheckTask) {
        try { stopCheckTask.cancel(); } catch (e) {}
        stopCheckTask = null;
    }
}

function markPlaybackStopped(reason) {
    cancelPendingStopCheck();
    var wasActive = (activeSecIdx !== -1 || queuedSecIdx !== -1);
    activeSecIdx = -1;
    queuedSecIdx = -1;
    activeSecPlaying = false;
    if (wasActive) {
        updateWindowUI();
        var label = activeSong ? ("Stopped: " + activeSong.name) : "Stopped";
        if (reason) label += " (" + reason + ")";
        updateStatusLabel(label);
    }
}

function anyTrackPlayingRow(rowIdx) {
    for (var t = 0; t < trackLastSlot.length; t++) {
        if (trackLastSlot[t] === rowIdx) return true;
    }
    return false;
}

function verifyIfActiveSectionStopped() {
    stopCheckTask = null;
    if (!activeSong || activeSecIdx < 0 || activeSecIdx >= activeSong.scenes.length) return;
    if (!activeSecPlaying) return;
    // Never clear while another section of this song is actively queued
    if (queuedSecIdx >= 0) return;
    var activeRow = activeSong.scenes[activeSecIdx].index;
    if (!anyTrackPlayingRow(activeRow)) {
        markPlaybackStopped("clips stopped");
    }
}

function scheduleStopCheck() {
    if (typeof Task !== "undefined") {
        cancelPendingStopCheck();
        stopCheckTask = new Task(verifyIfActiveSectionStopped, this);
        stopCheckTask.schedule(60);
    } else {
        verifyIfActiveSectionStopped();
    }
}

function onTransportPlayingChanged(playing) {
    var nowPlaying = (parseInt(playing, 10) === 1);
    var prev = isTransportPlaying;
    isTransportPlaying = nowPlaying;
    if (settingUpObservers || !initialized || nowPlaying === prev) return;

    if (!nowPlaying) {
        // Push 2 Play/Stop transport stopped -> clear active/queued highlight immediately
        markPlaybackStopped("transport stopped");
    } else if (activeSong && activeSong.scenes) {
        // Transport resumed -> re-highlight if any track is playing a scene of activeSong
        var scenes = activeSong.scenes;
        for (var k = 0; k < scenes.length; k++) {
            if (anyTrackPlayingRow(scenes[k].index)) {
                activeSecIdx = k;
                activeSecPlaying = true;
                updateWindowUI();
                updateStatusLabel("Playing: " + activeSong.name + " › " + scenes[k].name);
                return;
            }
        }
    }
}

function onTrackPlayingSlotChanged(trackIdx, slotIdx) {
    if (settingUpObservers || !initialized) {
        trackLastSlot[trackIdx] = slotIdx;
        return;
    }
    var prev = trackLastSlot[trackIdx];
    trackLastSlot[trackIdx] = slotIdx;
    if (slotIdx === prev) return;
    if (!activeSong || !activeSong.scenes) return;

    if (slotIdx < 0) {
        // A track stopped playing (e.g., Push 2 Stop Clip / Stop All Clips)
        if (activeSecPlaying && activeSecIdx >= 0 && activeSecIdx < activeSong.scenes.length) {
            var activeRow = activeSong.scenes[activeSecIdx].index;
            if (prev === activeRow && !anyTrackPlayingRow(activeRow)) {
                scheduleStopCheck();
            }
        }
        return;
    }

    // Match the newly playing scene row against the active song's sections
    var scenes = activeSong.scenes;
    for (var k = 0; k < scenes.length; k++) {
        if (scenes[k].index === slotIdx) {
            cancelPendingStopCheck();
            activeSecPlaying = true;
            if (queuedSecIdx === k) queuedSecIdx = -1;
            if (k !== activeSecIdx) {
                activeSecIdx = k;
                var secMenu = getObj("sec_menu", false);
                if (secMenu) {
                    suppressMenuEvents = true;
                    secMenu.message("set", activeSecIdx);
                    suppressMenuEvents = false;
                }
                updateWindowUI();
                updateStatusLabel("Playing: " + activeSong.name + " › " + scenes[k].name + " (row " + (slotIdx + 1) + ")");
            } else {
                updateWindowUI();
            }
            return;
        }
    }
}

function setupTrackObservers() {
    clearTrackObservers();
    var songApi;
    try {
        songApi = new LiveAPI("live_set");
    } catch (e) {
        return;
    }
    var trackCount = 0;
    try {
        trackCount = songApi.getcount("tracks");
    } catch (e) {
        return;
    }

    settingUpObservers = true;
    try {
        transportObserver = new LiveAPI(function (args) {
            if (args && args.length >= 2 && args[0] === "is_playing") {
                onTransportPlayingChanged(args[1]);
            }
        }, "live_set");
        transportObserver.property = "is_playing";
    } catch (e) {
        transportObserver = null;
    }
    try {
        selectedSceneObserver = new LiveAPI(function (args) {
            if (args && args.length >= 3 && args[0] === "selected_scene" && args[1] === "id") {
                onSelectedSceneChanged(args[2]);
            }
        }, "live_set view");
        selectedSceneObserver.property = "selected_scene";
    } catch (e) {
        selectedSceneObserver = null;
    }
    for (var t = 0; t < trackCount; t++) {
        trackLastSlot[t] = -1;
        (function (trackIdx) {
            try {
                var api = new LiveAPI(function (args) {
                    if (args && args.length >= 2 && args[0] === "playing_slot_index") {
                        onTrackPlayingSlotChanged(trackIdx, parseInt(args[1], 10));
                    }
                }, "live_set tracks " + trackIdx);
                api.property = "playing_slot_index";
                trackObservers.push(api);
            } catch (e) {
                // Skip tracks that cannot be observed
            }
        })(t);
    }
    settingUpObservers = false;
}

function setupActiveSongSceneObservers() {
    clearSceneObservers();
    queuedSecIdx = -1;
    if (!activeSong || !activeSong.scenes) return;

    var scenes = activeSong.scenes;
    var limit = Math.min(scenes.length, NUM_SECTIONS);
    settingUpObservers = true;
    for (var k = 0; k < limit; k++) {
        (function (secIdx, sceneRow) {
            try {
                var api = new LiveAPI(function (args) {
                    if (settingUpObservers || !initialized || !activeSong) return;
                    if (args && args.length >= 2 && args[0] === "is_triggered") {
                        var trig = parseInt(args[1], 10);
                        if (trig === 1) {
                            if (queuedSecIdx !== secIdx) {
                                queuedSecIdx = secIdx;
                                updateWindowUI();
                                if (secIdx < activeSong.scenes.length) {
                                    updateStatusLabel("Queued: " + activeSong.name + " › " + activeSong.scenes[secIdx].name);
                                }
                            }
                        } else if (queuedSecIdx === secIdx) {
                            queuedSecIdx = -1;
                            updateWindowUI();
                        }
                    }
                }, "live_set scenes " + sceneRow);
                api.property = "is_triggered";
                sceneObservers.push(api);
            } catch (e) {
                // Ignore unobservable scene
            }
        })(k, scenes[k].index);
    }
    settingUpObservers = false;
}

function populateSlotMenus() {
    suppressMenuEvents = true;
    for (var s = 0; s < NUM_SLOTS; s++) {
        var menu = getObj("slot_menu_" + s, true);
        if (!menu) continue;
        menu.message("clear");
        menu.message("append", "-- Select Song --");
        var selectedIdx = 0;
        var targetUpper = (slotSongNames[s] || "").toUpperCase();
        for (var i = 0; i < allSongs.length; i++) {
            var lbl = sanitizeMenuLabel(allSongs[i].name);
            menu.message("append", lbl);
            if (targetUpper && allSongs[i].name.toUpperCase() === targetUpper) {
                selectedIdx = i + 1;
            }
        }
        menu.message("set", selectedIdx);
    }
    suppressMenuEvents = false;
}

function updateDeviceSongMenu() {
    var songMenu = getObj("song_menu", false);
    if (!songMenu) return;
    var rangeArgs = ["_parameter_range"];
    for (var i = 0; i < NUM_SLOTS; i++) {
        var name = slotSongNames[i];
        var lbl = name ? ((i + 1) + ": " + shortLabel(name, 14)) : ((i + 1) + ": (empty)");
        rangeArgs.push(lbl);
    }
    suppressMenuEvents = true;
    songMenu.message.apply(songMenu, rangeArgs);
    songMenu.message("set", activeSlot);
    suppressMenuEvents = false;
}

function updateDeviceSectionMenu() {
    var secMenu = getObj("sec_menu", false);
    if (!secMenu) return;
    var rangeArgs = ["_parameter_range"];
    if (!activeSong || activeSong.scenes.length === 0) {
        rangeArgs.push("0: (no song)");
        rangeArgs.push("-");
    } else {
        var limit = Math.min(activeSong.scenes.length, NUM_SECTIONS);
        for (var i = 0; i < limit; i++) {
            var sc = activeSong.scenes[i];
            var prefix = (i === 0) ? "H: " : (i + ": ");
            rangeArgs.push(prefix + shortLabel(sc.name, 14));
        }
        if (limit === 1) {
            rangeArgs.push("-");
        }
    }
    suppressMenuEvents = true;
    secMenu.message.apply(secMenu, rangeArgs);
    secMenu.message("set", Math.max(0, activeSecIdx));
    suppressMenuEvents = false;
}

function updateWindowUI() {
    // 1. Update main title banner in floating window and compact device readout
    var titleText = activeSong
        ? (activeSong.name + (activeSong.tempo ? ("  (" + activeSong.tempo + " BPM)") : ""))
        : "No Song Selected — Pick Songs in Slots 1–8";
    var winTitle = getObj("win_title", true);
    if (winTitle) winTitle.message("set", titleText);

    var devReadout = getObj("dev_readout", false);
    if (devReadout) {
        var secName = (activeSong && activeSecIdx >= 0 && activeSecIdx < activeSong.scenes.length)
            ? ("  ›  " + activeSong.scenes[activeSecIdx].name)
            : (activeSong ? "  ›  (Stopped)" : "");
        devReadout.message("set", (activeSong ? activeSong.name : "(No song)") + secName);
    }

    // 2. Highlight active slot button in floating window
    for (var s = 0; s < NUM_SLOTS; s++) {
        var btn = getObj("slot_btn_" + s, true);
        if (!btn) continue;
        var hasSong = Boolean(slotSongNames[s] && songsByUpper[slotSongNames[s].toUpperCase()]);
        var isActive = (s === activeSlot && hasSong);
        btn.message("bgcolor", isActive ? COL_BG_ACTIVE : (hasSong ? COL_BG_DEFAULT : COL_BG_EMPTY));
        btn.message("textcolor", (isActive || hasSong) ? COL_TXT_LIGHT : COL_TXT_DIM);
    }

    // 3. Update the 16 section buttons in floating window (colored to match Ableton scenes)
    var sceneCount = activeSong ? activeSong.scenes.length : 0;
    for (var i = 0; i < NUM_SECTIONS; i++) {
        var sbtn = getObj("sec_btn_" + i, true);
        var sico = getObj("sec_ico_" + i, true);
        var sring = getObj("sec_ring_" + i, true);
        if (!sbtn) continue;
        if (i < sceneCount) {
            var sc = activeSong.scenes[i];
            var isActive = (i === activeSecIdx);
            var isQueued = (i === queuedSecIdx && !isActive);
            var isSelected = (i === selectedSecIdx);
            var tag = (i === 0) ? "HDR: " : (i + ". ");
            var iconStr = isActive ? "▶" : (isQueued ? "⏳" : "");
            var label = tag + shortLabel(sc.name, 21);
            var baseRgb = getSectionBaseRgb(sc, i === 0);
            var bgCol = shadeButtonRgba(baseRgb, isActive);
            var txtCol = contrastTextColor(bgCol);

            sbtn.message("text", sico ? label : (label + (iconStr ? ("  " + iconStr) : "")));
            sbtn.message("texton", sico ? label : (label + (iconStr ? ("  " + iconStr) : "")));
            sbtn.message("bgcolor", bgCol);
            sbtn.message("bgoncolor", bgCol);
            sbtn.message("textcolor", txtCol);
            sbtn.message("textoncolor", txtCol);
            sbtn.message("textovercolor", txtCol);
            if (sico) {
                sico.message("set", iconStr);
                sico.message("textcolor", txtCol);
            }
            if (sring) {
                sring.hidden = isSelected ? 0 : 1;
                sring.message("bgfillcolor", isSelected ? COL_RING_ON : COL_RING_OFF);
            }
        } else {
            sbtn.message("text", "—");
            sbtn.message("texton", "—");
            sbtn.message("bgcolor", COL_BG_EMPTY);
            sbtn.message("bgoncolor", COL_BG_EMPTY);
            sbtn.message("textcolor", COL_TXT_DIM);
            sbtn.message("textoncolor", COL_TXT_DIM);
            sbtn.message("textovercolor", COL_TXT_DIM);
            if (sico) {
                sico.message("set", "");
            }
            if (sring) {
                sring.hidden = 1;
                sring.message("bgfillcolor", COL_RING_OFF);
            }
        }
    }
}

function updateStatusLabel(msg) {
    var statusObj = getObj("win_status", true);
    if (statusObj) statusObj.message("set", msg);
}

function fireSceneEntry(sceneEntry) {
    if (!sceneEntry) return;
    try {
        var scApi = new LiveAPI("live_set scenes " + sceneEntry.index);
        // Select scene in Live Session View so screen follows along
        var viewApi = new LiveAPI("live_set view");
        viewApi.set("selected_scene", "id", scApi.id);
        // Fire the scene
        scApi.call("fire");
    } catch (e) {
        post("FJHH SetlistLauncher: error firing scene " + sceneEntry.index + ": " + e + "\n");
    }
}

function refreshActiveSongFromSlot(shouldFireHeader) {
    cancelPendingStopCheck();
    var name = slotSongNames[activeSlot] || "";
    var found = name ? songsByUpper[name.toUpperCase()] : null;
    activeSong = found || null;
    activeSecIdx = activeSong ? 0 : -1;
    queuedSecIdx = -1;
    activeSecPlaying = false;

    setupActiveSongSceneObservers();
    syncSelectedSceneFromLive();
    updateDeviceSectionMenu();
    updatePushBankLabels();
    updateWindowUI();

    if (shouldFireHeader && activeSong && activeSong.scenes.length > 0) {
        fireSceneEntry(activeSong.scenes[0]);
        updateStatusLabel("Loaded song " + (activeSlot + 1) + ": " + activeSong.name + " (row " + (activeSong.startIndex + 1) + ")");
    }
}

// --- Command Handlers (called via deferlow from UI / Push 2) ---

function set_slot(slotIdx, menuIdx) {
    if (suppressMenuEvents) return;
    slotIdx = parseInt(slotIdx, 10);
    menuIdx = parseInt(menuIdx, 10);
    if (isNaN(slotIdx) || slotIdx < 0 || slotIdx >= NUM_SLOTS) return;

    if (menuIdx <= 0 || menuIdx > allSongs.length) {
        slotSongNames[slotIdx] = "";
    } else {
        slotSongNames[slotIdx] = allSongs[menuIdx - 1].name;
    }

    persistSlots();
    updateDeviceSongMenu();

    if (slotIdx === activeSlot) {
        refreshActiveSongFromSlot(false);
    } else {
        updateWindowUI();
    }
}

function pick_slot(slotIdx) {
    if (suppressMenuEvents) return;
    slotIdx = parseInt(slotIdx, 10);
    if (isNaN(slotIdx) || slotIdx < 0 || slotIdx >= NUM_SLOTS) return;

    activeSlot = slotIdx;
    var songMenu = getObj("song_menu", false);
    if (songMenu) {
        suppressMenuEvents = true;
        songMenu.message("set", activeSlot);
        suppressMenuEvents = false;
    }
    refreshActiveSongFromSlot(true);
}

function stepSong(delta) {
    // Find the next/previous populated slot in tonight's setlist (wrapping around)
    for (var offset = 1; offset <= NUM_SLOTS; offset++) {
        var idx = (activeSlot + delta * offset + NUM_SLOTS * 2) % NUM_SLOTS;
        var name = slotSongNames[idx];
        if (name && songsByUpper[name.toUpperCase()]) {
            pick_slot(idx);
            return;
        }
    }
}

function next_song() {
    stepSong(1);
}

function prev_song() {
    stepSong(-1);
}

function select_sec(secIdx) {
    if (suppressMenuEvents) return;
    secIdx = parseInt(secIdx, 10);
    if (!activeSong || isNaN(secIdx) || secIdx < 0 || secIdx >= activeSong.scenes.length) return;
    activeSecIdx = secIdx;
    updateWindowUI();
}

function fire_selected_sec() {
    if (!activeSong || activeSecIdx < 0 || activeSecIdx >= activeSong.scenes.length) return;
    cancelPendingStopCheck();
    activeSecPlaying = false;
    var sc = activeSong.scenes[activeSecIdx];
    fireSceneEntry(sc);
    updateWindowUI();
    updateStatusLabel("Fired: " + activeSong.name + " › " + sc.name + " (row " + (sc.index + 1) + ")");
}

function fire_sec(secIdx) {
    secIdx = parseInt(secIdx, 10);
    if (!activeSong || isNaN(secIdx) || secIdx < 0 || secIdx >= activeSong.scenes.length) return;
    activeSecIdx = secIdx;
    var secMenu = getObj("sec_menu", false);
    if (secMenu) {
        suppressMenuEvents = true;
        secMenu.message("set", activeSecIdx);
        suppressMenuEvents = false;
    }
    fire_selected_sec();
}

function next_sec() {
    if (!activeSong || activeSong.scenes.length === 0) return;
    if (activeSecIdx < 0) {
        fire_sec(activeSong.scenes.length > 1 ? 1 : 0);
        return;
    }
    var next = (activeSecIdx < activeSong.scenes.length - 1) ? (activeSecIdx + 1) : 0;
    fire_sec(next);
}

function prev_sec() {
    if (!activeSong || activeSong.scenes.length === 0) return;
    if (activeSecIdx < 0) {
        fire_sec(activeSong.scenes.length - 1);
        return;
    }
    var prev = (activeSecIdx > 0) ? (activeSecIdx - 1) : (activeSong.scenes.length - 1);
    fire_sec(prev);
}

function fire_header() {
    if (!activeSong || activeSong.scenes.length === 0) return;
    fire_sec(0);
}
