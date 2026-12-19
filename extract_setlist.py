import argparse
import csv
import datetime
import difflib
import gzip
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from zoneinfo import ZoneInfo

SCRIPT_DIR = Path(__file__).resolve().parent
TITLE_SLIDES_DIR = SCRIPT_DIR / "website" / "assets" / "images" / "title-slides"
PACIFIC_TZ = ZoneInfo("America/Los_Angeles")
DEFAULT_ALS_PATH = (
    "/Users/walker/Documents/AbletonLive/FJHH-HallOfFame Project/"
    "FJHH-HallOfFame-ASCEND26.als"
)
DEFAULT_HOF_CSV = SCRIPT_DIR / "FJHH songs - Hall of Fame.csv"
DEFAULT_TRACK_NAME = "MoveRect"
DEFAULT_DEVICE_MATCH = "MoveClipGrid"

TRACK_TAGS = {"MidiTrack", "AudioTrack", "GroupTrack", "ReturnTrack"}
# Utility scenes often kept in a fixed pad slot rather than as a show song
UTILITY_SCENES = {"solo piano", "waitingroom"}


def open_ableton_xml(path):
    """Open an Ableton .als (gzipped XML) or plain .xml file as a binary stream."""
    with open(path, "rb") as probe:
        magic = probe.read(2)
    if magic == b"\x1f\x8b":
        return gzip.open(path, "rb")
    return open(path, "rb")


def clean_tempo(tempo_str):
    if not tempo_str:
        return ""
    try:
        val = float(tempo_str)
        return str(int(val)) if val.is_integer() else f"{val:.1f}"
    except ValueError:
        return tempo_str


def most_recent_friday(today=None):
    """Return the most recent Friday (including today if Friday) in Pacific Time."""
    if today is None:
        today = datetime.datetime.now(PACIFIC_TZ).date()
    days_since_friday = (today.weekday() - 4) % 7
    return today - datetime.timedelta(days=days_since_friday)


def format_sheet_date(date_obj):
    """Format a date as M/D/YYYY (matching FJHH songs - Songs.csv)."""
    return f"{date_obj.month}/{date_obj.day}/{date_obj.year}"


def parse_date_arg(value):
    """Parse YYYY-MM-DD or M/D/YYYY into a datetime.date."""
    value = value.strip()
    for fmt in ("%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Invalid date '{value}'. Expected YYYY-MM-DD or M/D/YYYY.")


def detect_highest_slide(slides_dir=TITLE_SLIDES_DIR):
    """Return the highest episode number found in website/assets/images/title-slides."""
    if not slides_dir.is_dir():
        return None
    highest = None
    pattern = re.compile(r"^episode-(\d+)\.(?:jpe?g|png)$", re.IGNORECASE)
    for entry in slides_dir.iterdir():
        match = pattern.match(entry.name)
        if match:
            num = int(match.group(1))
            if highest is None or num > highest:
                highest = num
    return highest


def copy_to_clipboard(text):
    """Copy text to the macOS clipboard via pbcopy, preserving literal tabs."""
    subprocess.run(["pbcopy"], input=text.encode("utf-8"), check=True)


def normalize_title(name, strip_leading_article=False):
    """Normalize song titles for matching Ableton scene labels to Hall of Fame titles."""
    s = name.strip().upper()
    # Expand common Ableton shorthand and strip status markers
    s = re.sub(r"\bTWNB\b", "THERE WILL NEVER BE", s)
    s = re.sub(r"\bXMAS\b", "CHRISTMAS", s)
    s = re.sub(r"\b(READY|LOFI)\b", " ", s)
    # Remove punctuation (including curly quotes/apostrophes)
    s = re.sub(r"['’`]", "", s)
    s = re.sub(r"[^A-Z0-9\s]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    if strip_leading_article:
        s = re.sub(r"^(A|AN|THE)\s+", "", s)
    return s


def load_hall_of_fame(csv_path):
    """Load canonical song entries from 'FJHH songs - Hall of Fame.csv'."""
    path = Path(csv_path).expanduser()
    if not path.exists():
        return []

    entries = []
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        try:
            header = [h.strip().lower() for h in next(reader)]
        except StopIteration:
            return []

        def col_idx(name, fallback=None):
            return header.index(name) if name in header else fallback

        title_i = col_idx("title", 1)
        style_i = col_idx("style")
        composer_i = col_idx("composer")

        for row in reader:
            if title_i is None or len(row) <= title_i:
                continue
            title = row[title_i].strip()
            if not title or title.lower() == "title":
                continue
            style = row[style_i].strip() if style_i is not None and len(row) > style_i else ""
            composer = row[composer_i].strip() if composer_i is not None and len(row) > composer_i else ""
            entries.append(
                {
                    "title": title,
                    "style": style,
                    "composer": composer,
                    "norm": normalize_title(title),
                    "norm_no_art": normalize_title(title, strip_leading_article=True),
                }
            )
    return entries


def match_hall_of_fame(scene_name, hof_entries):
    """Match an Ableton scene name against Hall of Fame entries."""
    if not hof_entries or not scene_name:
        return None, None

    raw_lower = scene_name.strip().lower()
    norm = normalize_title(scene_name)
    norm_no_art = normalize_title(scene_name, strip_leading_article=True)

    # 1. Exact case-insensitive match
    for entry in hof_entries:
        if entry["title"].lower() == raw_lower:
            return entry, "exact"

    # 2. Exact normalized match (handles punctuation, apostrophes, XMAS, READY, leading articles)
    for entry in hof_entries:
        if entry["norm"] == norm or (norm_no_art and entry["norm_no_art"] == norm_no_art):
            return entry, "normalized"

    # 3. Substring containment on normalized strings (picks tightest match)
    if len(norm) >= 4:
        candidates = []
        for entry in hof_entries:
            en = entry["norm"]
            if not en:
                continue
            if norm in en or (len(en) >= 4 and en in norm):
                score = min(len(norm), len(en)) / max(len(norm), len(en))
                candidates.append((score, entry))
        if candidates:
            candidates.sort(key=lambda x: x[0], reverse=True)
            return candidates[0][1], "substring"

    # 4. Fuzzy match fallback
    best_entry = None
    best_ratio = 0.0
    for entry in hof_entries:
        ratio = difflib.SequenceMatcher(None, norm, entry["norm"]).ratio()
        if ratio > best_ratio:
            best_ratio = ratio
            best_entry = entry
    if best_entry is not None and best_ratio >= 0.72:
        return best_entry, f"fuzzy ({best_ratio:.2f})"

    return None, None


def parse_mxd_blob(device_elem):
    """Decode the hex-encoded JSON inside <BlobSlot>/<Value>/<MxDBlob>/<Blob>."""
    blob_elem = device_elem.find(".//BlobSlot/Value/MxDBlob/Blob")
    if blob_elem is None or not blob_elem.text:
        return {}
    hex_str = "".join(blob_elem.text.split())
    if not hex_str:
        return {}
    raw = bytes.fromhex(hex_str).rstrip(b"\x00").decode("utf-8", errors="replace")
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return {}


def get_track_names(track_elem):
    names = []
    name_block = track_elem.find("Name")
    if name_block is not None:
        for tag in ("UserName", "EffectiveName"):
            el = name_block.find(tag)
            if el is not None and el.get("Value"):
                names.append(el.get("Value").strip())
    return names


def find_device_in_track(track_elem, device_match):
    target = device_match.lower()
    for dev in track_elem.findall(".//MxDeviceMidiEffect"):
        for path_tag in ("Path", "RelativePath"):
            el = dev.find(f".//PatchSlot/Value/MxPatchRef/FileRef/{path_tag}")
            if el is not None and target in el.get("Value", "").lower():
                return dev
    return None


def extract_setlist(als_path, track_name=DEFAULT_TRACK_NAME, device_match=DEFAULT_DEVICE_MATCH):
    """Stream-parse an Ableton .als/.xml file and extract the MoveClipGrid setlist."""
    path = Path(als_path).expanduser()
    if not path.exists():
        print(f"Error: File not found: {path}", file=sys.stderr)
        sys.exit(1)

    track_found = False
    device_found = False
    id_refs = []      # [(slot_idx, ref_id, obj_name, lom_id)]
    blob_data = {}
    scenes_by_index = {}
    scenes_by_lom_id = {}
    scene_index = 0

    with open_ableton_xml(path) as stream:
        context = ET.iterparse(stream, events=("end",))
        for _event, elem in context:
            tag = elem.tag

            if tag in TRACK_TAGS:
                if not device_found:
                    names = get_track_names(elem)
                    if any(n.lower() == track_name.lower() for n in names):
                        track_found = True
                        dev = find_device_in_track(elem, device_match)
                        if dev is not None:
                            device_found = True
                            blob_data = parse_mxd_blob(dev)
                            slot_idx = 0
                            for ref in dev.findall(".//IdRefList/IdRefList/MxDIdRef"):
                                obj_el = ref.find("Name")
                                lom_el = ref.find("LomId")
                                obj_name = obj_el.get("Value", "") if obj_el is not None else ""
                                lom_id = lom_el.get("Value", "") if lom_el is not None else ""
                                if obj_name.endswith("::obj-93"):
                                    slot_idx += 1
                                    id_refs.append((slot_idx, ref.get("Id", ""), obj_name, lom_id))
                elem.clear()

            elif tag == "Scene":
                name_el = elem.find("Name")
                lom_el = elem.find("LomId")
                tempo_el = elem.find("Tempo")
                scene_info = {
                    "index": scene_index,
                    "id": elem.get("Id", ""),
                    "lom_id": lom_el.get("Value", "") if lom_el is not None else "",
                    "name": name_el.get("Value", "").strip() if name_el is not None else "",
                    "tempo": clean_tempo(tempo_el.get("Value", "")) if tempo_el is not None else "",
                }
                scenes_by_index[scene_index] = scene_info
                if scene_info["lom_id"]:
                    scenes_by_lom_id[scene_info["lom_id"]] = scene_info
                scene_index += 1
                elem.clear()

    if not track_found:
        print(f"Error: Track '{track_name}' not found in {path}.", file=sys.stderr)
        sys.exit(1)
    if not device_found:
        print(
            f"Error: Device matching '{device_match}' not found on track '{track_name}'.",
            file=sys.stderr,
        )
        sys.exit(1)

    slots = []
    for slot_idx, ref_id, obj_name, lom_id in id_refs:
        scene = scenes_by_lom_id.get(lom_id)
        if scene is not None:
            slots.append(
                {
                    "slot": slot_idx,
                    "ref_id": ref_id,
                    "obj_name": obj_name,
                    "lom_id": lom_id,
                    "scene_index": scene["index"],
                    "name": scene["name"],
                    "tempo": scene["tempo"],
                }
            )

    blob_choosers = []
    for key, val in sorted(blob_data.items()):
        if key.startswith("track_Chooser") and isinstance(val, list) and val:
            idx = val[0]
            scene = scenes_by_index.get(idx)
            blob_choosers.append(
                {
                    "key": key,
                    "scene_index": idx,
                    "name": scene["name"] if scene else "",
                    "lom_id": scene["lom_id"] if scene else "",
                    "tempo": scene["tempo"] if scene else "",
                }
            )

    return {
        "file": str(path),
        "total_scenes": scene_index,
        "slots": slots,
        "blob_choosers": blob_choosers,
        "all_id_refs": id_refs,
    }


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Extract the setlist from the MoveClipGrid device on the MoveRect "
            "track of an Ableton Live (.als or .xml) session and match against "
            "the Hall of Fame CSV."
        )
    )
    parser.add_argument(
        "als_file",
        nargs="?",
        default=DEFAULT_ALS_PATH,
        help=f"Path to Ableton .als or .xml file (default: {DEFAULT_ALS_PATH}).",
    )
    parser.add_argument(
        "--hof-csv",
        default=str(DEFAULT_HOF_CSV),
        help=f"Path to Hall of Fame CSV (default: {DEFAULT_HOF_CSV}).",
    )
    parser.add_argument(
        "--track",
        default=DEFAULT_TRACK_NAME,
        help=f"Ableton track name (default: {DEFAULT_TRACK_NAME}).",
    )
    parser.add_argument(
        "--device",
        default=DEFAULT_DEVICE_MATCH,
        help=f"Substring of Max for Live device filename (default: {DEFAULT_DEVICE_MATCH}).",
    )
    parser.add_argument(
        "--show",
        "--episode",
        dest="show",
        help="Episode number for spreadsheet output (defaults to highest episode-*.jpg in title-slides).",
    )
    parser.add_argument(
        "--date",
        help="Show date in YYYY-MM-DD or M/D/YYYY format (defaults to most recent Friday).",
    )
    parser.add_argument(
        "--copy",
        action="store_true",
        help="Copy the tab-separated rows directly to the macOS clipboard (preserves true tabs for Google Sheets).",
    )
    parser.add_argument(
        "--include-utility",
        action="store_true",
        help="Include utility scenes such as 'solo piano' in the numbered setlist.",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Show raw MoveClipGrid IdRefList slots and MxDBlob track_Chooser entries.",
    )

    args = parser.parse_args()

    if args.date:
        try:
            show_date = parse_date_arg(args.date)
        except ValueError as exc:
            parser.error(str(exc))
    else:
        show_date = most_recent_friday()
    sheet_date = format_sheet_date(show_date)

    if args.show is not None:
        episode_num = str(args.show).strip()
    else:
        detected = detect_highest_slide()
        episode_num = str(detected) if detected is not None else ""

    hof_entries = load_hall_of_fame(args.hof_csv)
    if not hof_entries:
        print(f"Warning: Could not load Hall of Fame CSV from {args.hof_csv}", file=sys.stderr)

    result = extract_setlist(args.als_file, track_name=args.track, device_match=args.device)

    songs = []
    utility = []
    for entry in result["slots"]:
        if not args.include_utility and entry["name"].lower() in UTILITY_SCENES:
            utility.append(entry)
        else:
            hof_match, match_kind = match_hall_of_fame(entry["name"], hof_entries)
            entry["hof"] = hof_match
            entry["match_kind"] = match_kind
            songs.append(entry)

    print(f"File: {result['file']}")
    print(f"Total scenes scanned: {result['total_scenes']} | Hall of Fame songs loaded: {len(hof_entries)}\n")
    print("Setlist (matched to Hall of Fame):")
    if not songs:
        print("  (No song scenes mapped in MoveClipGrid.)")
    else:
        for i, entry in enumerate(songs, 1):
            tempo_str = f" ({entry['tempo']} BPM)" if entry["tempo"] else ""
            hof = entry["hof"]
            if hof:
                details = []
                if hof["composer"]:
                    details.append(hof["composer"])
                if hof["style"]:
                    details.append(hof["style"])
                meta_str = f" — {', '.join(details)}" if details else ""
                ableton_note = (
                    f"  [Ableton: {entry['name']}]"
                    if hof["title"].lower() != entry["name"].lower()
                    else ""
                )
                print(f"  {i}. {hof['title']}{tempo_str}{meta_str}{ableton_note}")
            else:
                print(f"  {i}. {entry['name']}{tempo_str}  [No Hall of Fame match]")

        tsv_lines = []
        for i, entry in enumerate(songs, 1):
            title = entry["hof"]["title"] if entry["hof"] else entry["name"]
            # Columns: Date, Episode #, Setlist #, unused1, unused2, unused3, Songname
            tsv_lines.append(f"{sheet_date}\t{episode_num}\t{i}\t\t\t\t{title}")
        tsv_block = "\n".join(tsv_lines)

        print("\nSpreadsheet TSV (Date, Episode #, Setlist #, unused1, unused2, unused3, Songname):")
        print(tsv_block)
        if args.copy:
            try:
                copy_to_clipboard(tsv_block + "\n")
                print("\nCopied tab-separated rows to clipboard — press Cmd+V in Google Sheets.")
            except Exception as exc:
                print(f"\nWarning: Could not copy to clipboard: {exc}", file=sys.stderr)
        else:
            print("\nTip: Run with --copy to put true tabs straight on your clipboard (Terminal mouse-copy converts tabs to spaces).")

    if utility:
        print("\nOther mapped utility slots:")
        for entry in utility:
            print(f"  - Slot {entry['slot']}: {entry['name']}")

    if args.debug:
        print("\n--- Debug: IdRefList (obj-*::obj-93) ---")
        for slot_idx, ref_id, obj_name, lom_id in result["all_id_refs"]:
            matched = next((s for s in result["slots"] if s["slot"] == slot_idx), None)
            if matched:
                hof = matched.get("hof")
                hof_str = f" -> HOF: {hof['title']!r} ({matched['match_kind']})" if hof else ""
                label = f"scene[{matched['scene_index']}] = {matched['name']!r}{hof_str}"
            else:
                label = "(unmapped)"
            print(f"  slot {slot_idx:2d} | Id={ref_id:2s} | {obj_name:16s} | LomId={lom_id:5s} | {label}")

        print("\n--- Debug: MxDBlob track_Chooser ---")
        for item in result["blob_choosers"]:
            print(f"  {item['key']:18s} -> scene[{item['scene_index']:4d}] (LomId={item['lom_id']}) {item['name']!r}")


if __name__ == "__main__":
    main()
