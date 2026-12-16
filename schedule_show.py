import argparse
import datetime
import re
import shlex
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import schedule_mailchimp
import schedule_stream

SCRIPT_DIR = Path(__file__).resolve().parent
TITLE_SLIDES_DIR = SCRIPT_DIR / "website" / "assets" / "images" / "title-slides"
PACIFIC_TZ = ZoneInfo("America/Los_Angeles")


def detect_highest_slide(slides_dir=TITLE_SLIDES_DIR):
    """Return (highest_episode_num, filename) from the title-slides directory."""
    highest_num = None
    highest_name = None
    if not slides_dir.is_dir():
        return None, None

    pattern = re.compile(r"^episode-(\d+)\.(?:jpe?g|png)$", re.IGNORECASE)
    for entry in slides_dir.iterdir():
        match = pattern.match(entry.name)
        if match:
            num = int(match.group(1))
            if highest_num is None or num > highest_num:
                highest_num = num
                highest_name = entry.name

    return highest_num, highest_name


def next_friday(today=None):
    """Return the upcoming Friday (or today if today is Friday) in Pacific Time."""
    if today is None:
        today = datetime.datetime.now(PACIFIC_TZ).date()
    days_ahead = (4 - today.weekday()) % 7
    return today + datetime.timedelta(days=days_ahead)


def mailchimp_schedule_dt(show_date):
    """Return the Wednesday 9:00 AM Pacific datetime for the given show date."""
    days_to_sub = show_date.weekday() - 2  # Wednesday = 2
    if days_to_sub <= 0:
        days_to_sub += 7
    wednesday = show_date - datetime.timedelta(days=days_to_sub)
    return datetime.datetime.combine(wednesday, datetime.time(9, 0), tzinfo=PACIFIC_TZ)


def default_thumbnail_for_show(show, slides_dir=TITLE_SLIDES_DIR):
    """Locate episode-<show>.jpg (or .jpeg/.png) in title-slides, defaulting to .jpg."""
    for ext in ("jpg", "jpeg", "png"):
        candidate = slides_dir / f"episode-{show}.{ext}"
        if candidate.exists():
            return candidate
    return slides_dir / f"episode-{show}.jpg"


def prompt_with_default(label, default=None):
    prompt = f"{label} [{default}]: " if default is not None else f"{label}: "
    raw = input(prompt).strip()
    return raw if raw else (str(default) if default is not None else "")


def resolve_inputs(args):
    # 1. Show number
    if args.show is not None:
        show = str(args.show).strip()
    else:
        highest_num, highest_name = detect_highest_slide()
        default_show = highest_num
        hint = f" (latest slide: {highest_name})" if highest_name else ""
        show = prompt_with_default(f"Show number{hint}", default_show)
        if not show:
            print("Error: Show number is required.", file=sys.stderr)
            sys.exit(1)

    # 2. Show date
    if args.date is not None:
        date_str = args.date.strip()
        try:
            show_date = datetime.date.fromisoformat(date_str)
        except ValueError:
            print(f"Error: Invalid --date '{date_str}'. Expected YYYY-MM-DD format.", file=sys.stderr)
            sys.exit(1)
    else:
        default_date = next_friday()
        while True:
            raw = prompt_with_default(
                f"Show date YYYY-MM-DD ({default_date.strftime('%A')})",
                default_date.isoformat(),
            )
            try:
                show_date = datetime.date.fromisoformat(raw)
                date_str = show_date.isoformat()
                break
            except ValueError:
                print(f"  Invalid date '{raw}'. Please use YYYY-MM-DD.")

    # 3. Thumbnail path
    if args.thumbnail is not None:
        thumb_path = Path(args.thumbnail).expanduser()
        if not thumb_path.is_absolute() and not thumb_path.exists():
            alt = SCRIPT_DIR / thumb_path
            if alt.exists():
                thumb_path = alt
        if not thumb_path.exists():
            print(f"Error: Thumbnail file not found: {thumb_path}", file=sys.stderr)
            sys.exit(1)
    else:
        thumb_path = default_thumbnail_for_show(show)
        while not thumb_path.exists():
            print(f"Warning: Default thumbnail not found: {thumb_path}")
            entered = input("Path to cover slide image (or press Ctrl+C to cancel): ").strip()
            if not entered:
                continue
            candidate = Path(entered).expanduser()
            if not candidate.is_absolute() and not candidate.exists():
                alt = SCRIPT_DIR / candidate
                if alt.exists():
                    candidate = alt
            thumb_path = candidate

    # 4. Headline (interactive verbatim prompt if not passed via CLI)
    if args.headline is not None:
        headline = args.headline
    else:
        print("Enter headline (special characters like ! ' \" work verbatim; leave blank for default):")
        headline = input("Headline: ").strip()

    return {
        "show": show,
        "date_str": date_str,
        "show_date": show_date,
        "thumbnail": str(thumb_path),
        "headline": headline,
        "description": args.description,
        "preview_text": args.preview_text,
        "privacy": args.privacy,
        "template_name": args.template_name,
        "template_campaign": args.template_campaign,
        "auto_schedule": not args.draft_only,
    }


def print_leaderboard_reminder(studio_url):
    print("\n" + "!" * 60)
    print(" REMINDER: TURN OFF LIVE CHAT LEADERBOARD MANUALLY")
    print(" The YouTube API cannot disable the leaderboard.")
    print(" Open Studio -> Edit -> Customization -> uncheck Leaderboard:")
    print(f" {studio_url}")
    print("!" * 60)


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Schedule a Friday Jazz Happy Hour YouTube Live stream and its "
            "matching Mailchimp campaign in one step."
        )
    )
    parser.add_argument(
        "--show",
        help="Episode number (defaults to the highest episode-*.jpg in title-slides).",
    )
    parser.add_argument(
        "--date",
        help="Show date in YYYY-MM-DD format (defaults to upcoming Friday).",
    )
    parser.add_argument(
        "--thumbnail",
        help="Path to cover slide image (defaults to website/assets/images/title-slides/episode-<show>.jpg).",
    )
    parser.add_argument(
        "--headline",
        help="Custom headline (if omitted, you'll be prompted so special characters work verbatim).",
    )
    parser.add_argument(
        "--description",
        default="",
        help="Optional custom YouTube description body.",
    )
    parser.add_argument(
        "--preview-text",
        default="",
        help="Optional custom Mailchimp email preview text.",
    )
    parser.add_argument(
        "--privacy",
        choices=["public", "unlisted", "private"],
        default="public",
        help="YouTube broadcast privacy status (default: public).",
    )
    parser.add_argument(
        "--draft-only",
        action="store_true",
        help="Leave the Mailchimp campaign as a draft instead of auto-scheduling for Wednesday 9:00 AM Pacific.",
    )
    parser.add_argument(
        "--template-name",
        default="FJHH Template v1",
        help="Mailchimp fallback template name (default: 'FJHH Template v1').",
    )
    parser.add_argument(
        "--template-campaign",
        default="FJHH Template Campaign",
        help="Mailchimp master draft campaign name to replicate (default: 'FJHH Template Campaign').",
    )
    parser.add_argument(
        "-y",
        "--yes",
        action="store_true",
        help="Skip the pre-flight confirmation prompt.",
    )

    args = parser.parse_args()

    try:
        cfg = resolve_inputs(args)
    except KeyboardInterrupt:
        print("\nCancelled.")
        sys.exit(1)

    yt_start_dt = datetime.datetime.combine(
        cfg["show_date"], datetime.time(17, 0), tzinfo=PACIFIC_TZ
    )
    mc_sched_dt = mailchimp_schedule_dt(cfg["show_date"])
    headline_display = cfg["headline"] or f"(default for #{cfg['show']})"
    mc_mode = (
        f"Auto-schedule for {mc_sched_dt.strftime('%A, %B %d, %Y at %I:%M %p %Z')} ({mc_sched_dt.isoformat()})"
        if cfg["auto_schedule"]
        else "Save as DRAFT only"
    )

    print("\n" + "=" * 60)
    print(" PRE-FLIGHT SUMMARY")
    print("=" * 60)
    print(f"Show #:      {cfg['show']}")
    print(f"YouTube:     {yt_start_dt.strftime('%A, %B %d, %Y at %I:%M %p %Z')} ({cfg['privacy']})")
    print(f"Thumbnail:   {cfg['thumbnail']}")
    print(f"Headline:    {headline_display}")
    print(f"Mailchimp:   {mc_mode}")
    print("=" * 60)

    if not args.yes:
        try:
            confirm = input("Proceed? [Y/n]: ").strip().lower()
        except KeyboardInterrupt:
            print("\nCancelled.")
            sys.exit(1)
        if confirm not in ("", "y", "yes"):
            print("Aborted — nothing was scheduled.")
            sys.exit(0)

    # Step 1: YouTube Live Stream
    print("\n--- Step 1/2: Scheduling YouTube Live Stream ---")
    stream_result = schedule_stream.run_schedule_stream(
        show=cfg["show"],
        date_str=cfg["date_str"],
        thumbnail=cfg["thumbnail"],
        description=cfg["description"],
        headline=cfg["headline"],
        privacy=cfg["privacy"],
        print_summary=False,
    )

    # Step 2: Mailchimp Campaign
    print("\n--- Step 2/2: Creating Mailchimp Campaign ---")
    try:
        mc_result = schedule_mailchimp.run_schedule_mailchimp(
            show=cfg["show"],
            date_str=cfg["date_str"],
            yt_url=stream_result["watch_url"],
            preview_text=cfg["preview_text"],
            headline=cfg["headline"],
            template_name=cfg["template_name"],
            template_campaign=cfg["template_campaign"],
            auto_schedule=cfg["auto_schedule"],
            print_summary=False,
        )
    except (Exception, SystemExit) as exc:
        print("\n" + "!" * 60, file=sys.stderr)
        print(" MAILCHIMP FAILED (YouTube stream WAS created!)", file=sys.stderr)
        print("!" * 60, file=sys.stderr)
        print(f"YouTube Watch URL:  {stream_result['watch_url']}", file=sys.stderr)
        print(f"YouTube Studio URL: {stream_result['studio_url']}", file=sys.stderr)
        retry_parts = [
            ".venv/bin/python3",
            "schedule_mailchimp.py",
            "--show",
            shlex.quote(cfg["show"]),
            "--date",
            shlex.quote(cfg["date_str"]),
            "--yt-url",
            shlex.quote(stream_result["watch_url"]),
        ]
        if cfg["headline"]:
            retry_parts.extend(["--headline", shlex.quote(cfg["headline"])])
        if cfg["auto_schedule"]:
            retry_parts.append("--auto-schedule")
        print("\nRetry Mailchimp without duplicating the YouTube stream:", file=sys.stderr)
        print("  " + " ".join(retry_parts), file=sys.stderr)
        print_leaderboard_reminder(stream_result["studio_url"])
        if isinstance(exc, SystemExit):
            raise
        print(f"\nError details: {exc}", file=sys.stderr)
        sys.exit(1)

    # Final Combined Summary
    print("\n" + "=" * 60)
    print(" SHOW SUCCESSFULLY SCHEDULED!")
    print("=" * 60)
    print(f"Show #:         {cfg['show']}")
    print(f"Headline:       {mc_result['headline']}")
    print(f"YouTube Watch:  {stream_result['watch_url']}")
    print(f"YouTube Studio: {stream_result['studio_url']}")
    print(f"Mailchimp Edit: {mc_result['edit_url']}")
    if mc_result["scheduled"]:
        print(f"Mailchimp Sent: Scheduled for {mc_result['schedule_time_iso']}")
    elif cfg["auto_schedule"]:
        print("Mailchimp Sent: Saved as DRAFT (auto-schedule failed; schedule in Mailchimp UI)")
    else:
        print("Mailchimp Sent: Saved as DRAFT (--draft-only)")
    print("=" * 60)

    print_leaderboard_reminder(stream_result["studio_url"])


if __name__ == "__main__":
    main()
