import argparse
import csv
import json
import os
import re
import sys
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

# Read-only access to Google Sheets
SCOPES = ["https://www.googleapis.com/auth/spreadsheets.readonly"]

SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_CREDENTIALS = SCRIPT_DIR / "client_secrets.json"
DEFAULT_TOKEN = SCRIPT_DIR / "sheets_token.json"
CONFIG_FILE = SCRIPT_DIR / "sheets_config.json"
DEFAULT_OUTPUT_DIR = SCRIPT_DIR
DEFAULT_TABS = ["Songs", "Hall of Fame", "Episodes"]

# Volatile formula-driven columns that churn daily/weekly and are unused by generate_site.py.
# Headers and column positions are preserved; only cell values are blanked unless --raw is passed.
VOLATILE_COLUMNS = {
    "episodes": {"last play from setlist", "days since latest play in setlist"},
    "hall of fame": {"count", "latest", "days since"},
    "songs": {"url", "count", "most recent date"},
}


def extract_sheet_id(value):
    """Accept either a raw Google Spreadsheet ID or a full Google Sheets URL."""
    value = value.strip()
    match = re.search(r"/spreadsheets/d/([a-zA-Z0-9-_]+)", value)
    if match:
        return match.group(1)
    return value


def load_saved_sheet_id():
    if CONFIG_FILE.exists():
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            return data.get("sheet_id")
        except (OSError, json.JSONDecodeError):
            return None
    return None


def save_sheet_id(sheet_id):
    CONFIG_FILE.write_text(
        json.dumps({"sheet_id": sheet_id}, indent=2) + "\n",
        encoding="utf-8",
    )


def get_sheets_service(credentials_path=DEFAULT_CREDENTIALS, token_path=DEFAULT_TOKEN):
    """Authenticate with Google OAuth and return a Sheets API v4 client."""
    creds = None
    if token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)

    if not creds or not creds.valid:
        refreshed = False
        if creds and creds.expired and creds.refresh_token:
            print("Refreshing expired Google Sheets OAuth credentials...")
            try:
                creds.refresh(Request())
                refreshed = True
            except Exception as exc:
                print(f"Token refresh failed ({exc}). Re-authenticating...")
                token_path.unlink(missing_ok=True)

        if not refreshed:
            if not credentials_path.exists():
                print(
                    f"Error: Missing credentials file '{credentials_path}'.",
                    file=sys.stderr,
                )
                sys.exit(1)
            print("Opening browser for Google Sheets authentication...")
            flow = InstalledAppFlow.from_client_secrets_file(
                str(credentials_path), SCOPES
            )
            creds = flow.run_local_server(port=0)

        token_path.write_text(creds.to_json(), encoding="utf-8")

    return build("sheets", "v4", credentials=creds)


def sanitize_filename(name):
    return re.sub(r'[/\\?%*:|"<>]', "_", name).strip()


def blank_volatile_columns(tab_name, rows):
    """Blank cell values in volatile formula columns while keeping headers and column order intact."""
    targets = VOLATILE_COLUMNS.get(tab_name.strip().lower())
    if not targets or len(rows) <= 1:
        return rows, []

    header = rows[0]
    blank_indices = [
        idx for idx, col in enumerate(header) if col.strip().lower() in targets
    ]
    if not blank_indices:
        return rows, []

    cleaned = [header]
    for row in rows[1:]:
        new_row = list(row)
        for idx in blank_indices:
            if idx < len(new_row):
                new_row[idx] = ""
        cleaned.append(new_row)

    blanked_names = [header[idx].strip() for idx in blank_indices]
    return cleaned, blanked_names


def download_tabs(service, sheet_id, tab_names, output_dir, prefix=None, strip_volatile=True):
    """Fetch each requested tab from the spreadsheet and write it as a CSV."""
    try:
        meta = (
            service.spreadsheets()
            .get(
                spreadsheetId=sheet_id,
                fields="properties.title,sheets.properties.title",
            )
            .execute()
        )
    except HttpError as exc:
        print(f"\nError accessing spreadsheet '{sheet_id}': {exc}", file=sys.stderr)
        if exc.resp.status == 403:
            print(
                "\nIf this is your first time using Google Sheets with this project, "
                "enable the 'Google Sheets API' in Google Cloud Console and retry.",
                file=sys.stderr,
            )
        sys.exit(1)

    spreadsheet_title = meta.get("properties", {}).get("title", "FJHH songs")
    available_tabs = [
        s["properties"]["title"] for s in meta.get("sheets", [])
    ]

    missing = [tab for tab in tab_names if tab not in available_tabs]
    if missing:
        print(
            f"Error: Tab(s) not found in '{spreadsheet_title}': {', '.join(missing)}",
            file=sys.stderr,
        )
        print(f"Available tabs: {', '.join(available_tabs)}", file=sys.stderr)
        sys.exit(1)

    output_dir.mkdir(parents=True, exist_ok=True)
    file_prefix = prefix if prefix is not None else spreadsheet_title

    written_files = []
    for tab in tab_names:
        escaped_tab = tab.replace("'", "''")
        result = (
            service.spreadsheets()
            .values()
            .get(
                spreadsheetId=sheet_id,
                range=f"'{escaped_tab}'",
                valueRenderOption="FORMATTED_VALUE",
                dateTimeRenderOption="FORMATTED_STRING",
            )
            .execute()
        )
        rows = result.get("values", [])
        max_cols = max((len(row) for row in rows), default=0)
        padded_rows = [row + [""] * (max_cols - len(row)) for row in rows]

        blanked_names = []
        if strip_volatile:
            padded_rows, blanked_names = blank_volatile_columns(tab, padded_rows)

        filename = (
            f"{sanitize_filename(file_prefix)} - {sanitize_filename(tab)}.csv"
            if file_prefix
            else f"{sanitize_filename(tab)}.csv"
        )
        output_path = output_dir / filename

        with open(output_path, "w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerows(padded_rows)

        note = f" (blanked volatile columns: {', '.join(blanked_names)})" if blanked_names else ""
        print(f"Saved {len(padded_rows)} rows -> {output_path}{note}")
        written_files.append(output_path)

    return written_files


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Download tabs from the Friday Jazz Happy Hour Google Spreadsheet "
            "as CSV files."
        )
    )
    parser.add_argument(
        "--sheet-id",
        help=(
            "Google Spreadsheet ID or full URL. Once provided, it is saved to "
            "sheets_config.json so you don't have to pass it on future runs "
            "(can also be set via FJHH_SHEET_ID)."
        ),
    )
    parser.add_argument(
        "--tabs",
        nargs="+",
        default=DEFAULT_TABS,
        help=f"Tab names to export (default: {', '.join(DEFAULT_TABS)}).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=f"Directory to save CSV files (default: {DEFAULT_OUTPUT_DIR}).",
    )
    parser.add_argument(
        "--prefix",
        help="Optional filename prefix (defaults to the Google Spreadsheet title).",
    )
    parser.add_argument(
        "--raw",
        action="store_true",
        help="Keep volatile formula-driven columns (Days Since, Count, Most Recent date, URL) instead of blanking them.",
    )

    args = parser.parse_args()

    raw_sheet_id = (
        args.sheet_id or os.environ.get("FJHH_SHEET_ID") or load_saved_sheet_id()
    )
    if not raw_sheet_id:
        parser.error(
            "No spreadsheet ID configured yet. Pass --sheet-id with the "
            "Spreadsheet ID or full Google Sheets URL once to save it."
        )

    sheet_id = extract_sheet_id(raw_sheet_id)
    if args.sheet_id:
        save_sheet_id(sheet_id)
        print(f"Saved spreadsheet ID to {CONFIG_FILE.name} for future runs.")

    output_dir = args.output_dir.expanduser()

    service = get_sheets_service()
    download_tabs(
        service=service,
        sheet_id=sheet_id,
        tab_names=args.tabs,
        output_dir=output_dir,
        prefix=args.prefix,
        strip_volatile=not args.raw,
    )


if __name__ == "__main__":
    main()
