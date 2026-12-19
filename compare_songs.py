import argparse
import difflib
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from extract_setlist import (
    DEFAULT_ALS_PATH,
    DEFAULT_HOF_CSV,
    clean_tempo,
    load_hall_of_fame,
    normalize_title,
    open_ableton_xml,
)

# Common Ableton section cues, utility scenes, and divider headers to ignore as songs
CUE_BLOCKLIST = {
    "INTRO", "VERSE", "CHORUS", "LAST CHORUS", "HEAD", "LAST HEAD",
    "BREAK", "PICKUP", "BOMP", "VCV OFF", "MELODICER", "OUTRO", "SOLO",
    "VAMP", "TAG", "TAG ENDING", "ENDING", "END", "BRIDGE", "FORM", "DRUMS",
    "STOP", "RESET", "WAITINGROOM", "SOLO PIANO", "READY", "XMAS TUNES",
}

# Trailing section suffixes appended to lowercase song-start scenes (e.g. "montara VAMP", "sing sing sing 0")
TRAILING_SECTION_RE = re.compile(
    r"(?:\s+(?:INTRO|VAMP|HEAD|VERSE|CHORUS|RUBATO|FROM|FULL|SOLO|BREAKDOWN|READY|\d+))+$",
    re.IGNORECASE,
)


def is_cue_or_utility(name):
    upper = name.strip().upper()
    if len(upper) <= 1 or upper in CUE_BLOCKLIST:
        return True
    if re.match(r"^[A-Z]\s+\d+$", upper):
        return True
    return False


def strip_trailing_section_words(name):
    """Strip trailing Ableton section markers like 'montara VAMP' -> 'montara'."""
    cleaned = TRAILING_SECTION_RE.sub("", name.strip()).strip()
    return cleaned if cleaned else name.strip()


def load_ableton_songs(als_path):
    """Stream-parse an Ableton .als or .xml file and extract song-start scenes.

    Detects song starts either by:
      1. First non-blank scene immediately after a blank separator scene, or
      2. Any ALL-CAPS scene that is not a structural cue.
    """
    path = Path(als_path).expanduser()
    if not path.exists():
        print(f"Error: File not found: {path}", file=sys.stderr)
        sys.exit(1)

    songs = {}  # norm_key -> {"name": raw_name, "clean_name": stripped, "tempo": tempo, "scene_index": idx}
    scene_index = 0
    prev_was_blank = True

    with open_ableton_xml(path) as stream:
        context = ET.iterparse(stream, events=("end",))
        for _event, elem in context:
            if elem.tag == "Scene":
                name_elem = elem.find("Name")
                tempo_elem = elem.find("Tempo")
                name_clean = name_elem.get("Value", "").strip() if name_elem is not None else ""
                tempo_val = clean_tempo(tempo_elem.get("Value", "")) if tempo_elem is not None else ""

                if not name_clean:
                    prev_was_blank = True
                else:
                    is_song_start = (
                        not is_cue_or_utility(name_clean)
                        and (prev_was_blank or name_clean.isupper())
                    )
                    if is_song_start:
                        # Only strip trailing section words from non-ALL-CAPS scenes (like "montara VAMP")
                        display_name = (
                            name_clean if name_clean.isupper() else strip_trailing_section_words(name_clean)
                        )
                        norm_key = normalize_title(display_name)
                        if norm_key and not is_cue_or_utility(display_name) and norm_key not in songs:
                            songs[norm_key] = {
                                "name": name_clean,
                                "clean_name": display_name,
                                "tempo": tempo_val,
                                "scene_index": scene_index,
                            }
                    prev_was_blank = False

                scene_index += 1
                elem.clear()

    return list(songs.values()), scene_index


def compare_ableton_with_hof(ableton_songs, hof_entries):
    """Match Ableton song scenes against Hall of Fame entries (1-to-1 greedy best match)."""
    exact_matches = []
    close_matches = []
    unmatched_ableton = []

    available_hof = list(hof_entries)
    remaining_ableton = []

    # Pass 1: Exact case-insensitive match
    hof_by_lower = {e["title"].lower(): e for e in available_hof}
    matched_hof_lower = set()

    for song in sorted(ableton_songs, key=lambda x: x["clean_name"].lower()):
        key = song["clean_name"].lower()
        if key in hof_by_lower and key not in matched_hof_lower:
            exact_matches.append((song, hof_by_lower[key]))
            matched_hof_lower.add(key)
        else:
            remaining_ableton.append(song)

    available_hof = [e for e in available_hof if e["title"].lower() not in matched_hof_lower]

    # Pass 2: Exact normalized match (handles punctuation, apostrophes, XMAS, READY, leading articles)
    still_unmatched = []
    for song in remaining_ableton:
        norm = normalize_title(song["clean_name"])
        norm_no_art = normalize_title(song["clean_name"], strip_leading_article=True)
        hit = None
        for entry in available_hof:
            if entry["norm"] == norm or (norm_no_art and entry["norm_no_art"] == norm_no_art):
                hit = entry
                break
        if hit:
            close_matches.append((song, hit, "normalized"))
            available_hof.remove(hit)
        else:
            still_unmatched.append(song)

    # Pass 3: Substring containment (tightest match first)
    still_unmatched_2 = []
    for song in still_unmatched:
        norm = normalize_title(song["clean_name"])
        hit = None
        if len(norm) >= 4:
            candidates = []
            for entry in available_hof:
                en = entry["norm"]
                if en and (norm in en or (len(en) >= 4 and en in norm)):
                    score = min(len(norm), len(en)) / max(len(norm), len(en))
                    candidates.append((score, entry))
            if candidates:
                candidates.sort(key=lambda x: x[0], reverse=True)
                hit = candidates[0][1]
        if hit:
            close_matches.append((song, hit, "substring"))
            available_hof.remove(hit)
        else:
            still_unmatched_2.append(song)

    # Pass 4: Fuzzy match fallback
    for song in still_unmatched_2:
        norm = normalize_title(song["clean_name"])
        best_entry = None
        best_ratio = 0.0
        for entry in available_hof:
            ratio = difflib.SequenceMatcher(None, norm, entry["norm"]).ratio()
            if ratio > best_ratio:
                best_ratio = ratio
                best_entry = entry
        if best_entry is not None and best_ratio >= 0.72:
            close_matches.append((song, best_entry, f"fuzzy {best_ratio:.2f}"))
            available_hof.remove(best_entry)
        else:
            unmatched_ableton.append(song)

    return exact_matches, close_matches, unmatched_ableton, available_hof


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Compare song scene names in an Ableton Live (.als or .xml) session "
            "against FJHH songs - Hall of Fame.csv."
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
        "--show-close",
        action="store_true",
        help="Also print near/alternate-spelling matches between Ableton and Hall of Fame.",
    )

    args = parser.parse_args()

    hof_entries = load_hall_of_fame(args.hof_csv)
    if not hof_entries:
        print(f"Error: Could not load Hall of Fame CSV from {args.hof_csv}", file=sys.stderr)
        sys.exit(1)

    ableton_songs, total_scenes = load_ableton_songs(args.als_file)
    exact, close, only_ableton, only_hof = compare_ableton_with_hof(ableton_songs, hof_entries)

    print(f"Ableton file: {args.als_file}")
    print(f"Scanned {total_scenes} scenes -> {len(ableton_songs)} candidate song scenes")
    print(f"Hall of Fame CSV: {len(hof_entries)} songs")
    print(
        f"Matched: {len(exact) + len(close)} "
        f"({len(exact)} exact, {len(close)} close/alternate spelling)\n"
    )

    print("=" * 75)
    print(f" IN ABLETON SET BUT NOT IN HALL OF FAME ({len(only_ableton)})")
    print("=" * 75)
    if only_ableton:
        for song in sorted(only_ableton, key=lambda x: x["name"].lower()):
            tempo_str = f" ({song['tempo']} BPM)" if song["tempo"] else ""
            print(f"  - {song['name']}{tempo_str}")
    else:
        print("  None")

    print("\n" + "=" * 75)
    print(f" IN HALL OF FAME BUT NOT IN ABLETON SET ({len(only_hof)})")
    print("=" * 75)
    if only_hof:
        for entry in sorted(only_hof, key=lambda x: x["title"].lower()):
            style_str = f" [{entry['style']}]" if entry["style"] else ""
            print(f"  - {entry['title']}{style_str}")
    else:
        print("  None")

    if args.show_close:
        print("\n" + "=" * 75)
        print(f" ALTERNATE SPELLINGS / CLOSE MATCHES ({len(close)})")
        print("=" * 75)
        for song, entry, kind in sorted(close, key=lambda x: x[0]["name"].lower()):
            print(f"  Ableton: {song['name']:<32} ↔  HOF: {entry['title']} ({kind})")


if __name__ == "__main__":
    main()
