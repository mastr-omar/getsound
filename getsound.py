#!/usr/bin/env python3
"""
getsound — Fast, reliable SoundCloud album, range, and track downloader for Linux.

Examples:
    getsound -a -L "https://soundcloud.com/artist/sets/album" -W ~/Music
    getsound -a -n -L "https://soundcloud.com/artist/sets/album" -W ~/Music
    getsound -t -L "https://soundcloud.com/artist/track" -W ~/Music/Singles
    getsound -f 2 6 -L "https://soundcloud.com/artist/sets/album" -W ~/Music
    getsound -a -L "https://soundcloud.com/artist/sets/album" -W ./out -F flac -p 4
    sudo python3 getsound.py --update
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import threading
from pathlib import Path
from typing import Dict, List, Optional, Tuple

VERSION = "1.0.0"

# ANSI color helpers (automatically disabled if not a TTY or NO_COLOR is set)
USE_COLOR = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None
PRINT_LOCK = threading.Lock()


def c(text: str, code: str) -> str:
    return f"\033[{code}m{text}\033[0m" if USE_COLOR else text


def info(msg: str) -> None:
    with PRINT_LOCK:
        print(f"{c('[INFO]', '1;36')} {msg}", flush=True)


def success(msg: str) -> None:
    with PRINT_LOCK:
        print(f"{c('[OK]', '1;32')}   {msg}", flush=True)


def warn(msg: str) -> None:
    with PRINT_LOCK:
        print(f"{c('[WARN]', '1;33')} {msg}", file=sys.stderr, flush=True)


def error(msg: str) -> None:
    with PRINT_LOCK:
        print(f"{c('[ERR]', '1;31')}  {msg}", file=sys.stderr, flush=True)


SOUNDCLOUD_RE = re.compile(
    r"^https?://(www\.|m\.|on\.)?soundcloud\.com/.+",
    re.IGNORECASE,
)

SUPPORTED_FORMATS = ("mp3", "m4a", "opus", "flac", "wav", "best")
MAX_FILENAME_LEN = 180


def sanitize_dirname(name: str, max_bytes: int = 180) -> str:
    """Create a filesystem-safe directory name within Linux byte-length limits."""
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip().strip(".")
    if not cleaned:
        cleaned = "SoundCloud_Album"
    encoded = cleaned.encode("utf-8")
    if len(encoded) > max_bytes:
        cleaned = encoded[:max_bytes].decode("utf-8", errors="ignore").rstrip()
    return cleaned or "SoundCloud_Album"


def find_ytdlp() -> Optional[List[str]]:
    """Locate yt-dlp binary or fall back to python3 -m yt_dlp."""
    binary = shutil.which("yt-dlp")
    if binary:
        return [binary]
    try:
        res = subprocess.run(
            [sys.executable, "-m", "yt_dlp", "--version"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            check=False,
        )
        if res.returncode == 0:
            return [sys.executable, "-m", "yt_dlp"]
    except OSError:
        pass
    return None


def find_ffmpeg() -> Optional[str]:
    """Locate ffmpeg binary."""
    return shutil.which("ffmpeg")


def print_dependency_help(missing_ytdlp: bool, missing_ffmpeg: bool) -> None:
    """Print distro-friendly installation commands for missing dependencies."""
    if missing_ytdlp:
        warn("yt-dlp is required to download from SoundCloud.")
        print("  Install yt-dlp via one of these commands:")
        print("    • sudo pacman -S yt-dlp          (Arch Linux)")
        print("    • pipx install yt-dlp            (recommended cross-distro)")
        print("    • sudo apt install yt-dlp        (Debian / Ubuntu)")
        print("    • sudo dnf install yt-dlp        (Fedora)")
    if missing_ffmpeg:
        warn("ffmpeg is not installed (needed for MP3/FLAC conversion & cover art).")
        print("  Install ffmpeg via:")
        print("    • sudo pacman -S ffmpeg          (Arch Linux)")
        print("    • sudo apt install ffmpeg        (Debian / Ubuntu)")
        print("    • sudo dnf install ffmpeg        (Fedora)")


def check_dependencies() -> int:
    """Inspect environment and report yt-dlp / ffmpeg status."""
    ytdlp = find_ytdlp()
    ffmpeg = find_ffmpeg()

    if ytdlp:
        ver = subprocess.run(
            ytdlp + ["--version"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            check=False,
        ).stdout.strip()
        success(f"yt-dlp found ({' '.join(ytdlp)}, version {ver or 'unknown'})")
    else:
        error("yt-dlp not found.")

    if ffmpeg:
        success(f"ffmpeg found ({ffmpeg})")
    else:
        warn("ffmpeg not found (audio conversion and cover embedding disabled).")

    if not ytdlp or not ffmpeg:
        print()
        print_dependency_help(missing_ytdlp=not ytdlp, missing_ffmpeg=not ffmpeg)

    return 0 if ytdlp else 1


def install_or_update(source_override: Optional[str] = None) -> int:
    """Remove old getsound binary (if present) and install the target script cleanly."""
    if source_override and source_override != "__SELF__":
        source = Path(source_override).expanduser().resolve()
        if not source.is_file():
            error(f"Update file not found: {source}")
            return 1
    else:
        source = Path(__file__).resolve()

    is_root = hasattr(os, "geteuid") and os.geteuid() == 0

    system_path = Path("/usr/local/bin/getsound")
    sudo_user = os.environ.get("SUDO_USER")
    if is_root and sudo_user:
        user_home = Path(f"~{sudo_user}").expanduser()
    else:
        user_home = Path.home()
    user_path = user_home / ".local" / "bin" / "getsound"

    target_path = system_path if is_root else user_path
    old_other_path = user_path if is_root else system_path

    try:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        if target_path.exists() and target_path.resolve() != source:
            target_path.unlink()
            info(f"Removed previous installation at {target_path}")
        if target_path.resolve() != source:
            shutil.copy2(source, target_path)
        current_mode = target_path.stat().st_mode
        target_path.chmod(
            current_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH
        )
    except OSError as exc:
        error(f"Failed to install to {target_path}: {exc}")
        return 1

    # Clean up shadowed copy in ~/.local/bin when installing system-wide as root
    if is_root and old_other_path.exists() and old_other_path.resolve() != target_path.resolve():
        try:
            old_other_path.unlink()
            info(f"Cleaned up older user copy at {old_other_path}")
        except OSError:
            pass
    elif not is_root and old_other_path.exists():
        warn(
            f"An older system copy still exists at {old_other_path} and may take priority in PATH."
        )
        print(f"  Run with sudo to replace it cleanly: sudo python3 {source} --update")

    success(f"Installed getsound from {source} to {target_path}")

    if not is_root:
        path_entries = [
            str(Path(p).expanduser().resolve())
            for p in os.environ.get("PATH", "").split(os.pathsep)
            if p
        ]
        if str(target_path.parent.resolve()) not in path_entries:
            warn(f"{target_path.parent} is not currently in your PATH.")
            print("  Add this line to your ~/.bashrc or ~/.zshrc:")
            print('    export PATH="$HOME/.local/bin:$PATH"')

    return 0


def resolve_mode(
    album_flag: bool,
    track_flag: bool,
    track_range: Optional[Tuple[int, int]],
    url: str,
) -> str:
    """Determine download mode: 'list' (album/range) or 'track' (single)."""
    if album_flag or track_range is not None:
        return "list"
    if track_flag:
        return "track"
    return "list" if "/sets/" in url.lower() else "track"


def build_ytdlp_command(
    ytdlp_cmd: List[str],
    url: str,
    mode: str,
    out_dir: Path,
    audio_format: str,
    quality: str,
    jobs: int,
    no_subfolder: bool,
    no_archive: bool,
    no_cover: bool,
    dry_run: bool,
    cookies_browser: Optional[str],
    has_ffmpeg: bool,
    number_tracks: bool = False,
    track_range: Optional[Tuple[int, int]] = None,
    custom_template: Optional[str] = None,
    archive_path: Optional[Path] = None,
    quiet: bool = False,
) -> List[str]:
    """Construct the yt-dlp argument list."""
    cmd: List[str] = list(ytdlp_cmd)

    if custom_template is not None:
        cmd.append("--no-playlist")
        template = custom_template
    elif mode == "list":
        cmd.append("--yes-playlist")
        if track_range is not None:
            cmd.extend(["--playlist-items", f"{track_range[0]}-{track_range[1]}"])
        filename_part = (
            "%(playlist_index,autonumber)02d - %(title)s.%(ext)s"
            if number_tracks
            else "%(title)s.%(ext)s"
        )
        if no_subfolder:
            template = filename_part
        else:
            template = f"%(playlist_title,album,uploader)s/{filename_part}"
    else:
        cmd.append("--no-playlist")
        template = "%(title)s.%(ext)s"

    if dry_run:
        cmd.extend([
            "--flat-playlist",
            "--print",
            "%(playlist_index,autonumber)02d | %(title)s | %(uploader)s | %(duration_string)s",
            url,
        ])
        return cmd

    cmd.extend([
        "-P", str(out_dir),
        "-o", template,
        "-f", "bestaudio/best",
        "--trim-filenames", str(MAX_FILENAME_LEN),
        "--retries", "5",
        "--fragment-retries", "5",
        "--concurrent-fragments", str(max(1, jobs)),
        "--ignore-errors",
        "--continue",
        "--no-overwrites",
        "--newline",
    ])

    if quiet:
        cmd.extend(["--no-progress", "--quiet", "--no-warnings"])

    # Resume / skip already downloaded tracks
    if not no_archive:
        archive_file = archive_path or (out_dir / ".getsound_archive.txt")
        cmd.extend(["--download-archive", str(archive_file)])

    # Audio extraction, metadata, and JPG-converted album art (requires ffmpeg)
    if has_ffmpeg:
        if audio_format != "best":
            cmd.extend([
                "-x",
                "--audio-format", audio_format,
                "--audio-quality", str(quality),
            ])
        cmd.append("--embed-metadata")
        if not no_cover and audio_format in ("mp3", "m4a", "opus", "flac"):
            cmd.extend(["--embed-thumbnail", "--convert-thumbnails", "jpg"])
    elif audio_format != "best" and not quiet:
        warn(
            f"ffmpeg not found; downloading original stream instead of converting to '{audio_format}'."
        )

    if cookies_browser:
        cmd.extend(["--cookies-from-browser", cookies_browser])

    cmd.append(url)
    return cmd


def fetch_playlist_entries(
    ytdlp_cmd: List[str],
    url: str,
    cookies_browser: Optional[str],
) -> Tuple[Optional[str], List[Dict[str, str]]]:
    """Fetch playlist title and track URLs quickly via --flat-playlist --dump-single-json."""
    cmd = list(ytdlp_cmd) + ["--flat-playlist", "--dump-single-json", "--no-warnings"]
    if cookies_browser:
        cmd.extend(["--cookies-from-browser", cookies_browser])
    cmd.append(url)

    res = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if res.returncode != 0 or not res.stdout.strip():
        return None, []

    try:
        data = json.loads(res.stdout)
    except json.JSONDecodeError:
        return None, []

    raw_entries = data.get("entries") or []
    playlist_title = (
        data.get("title")
        or data.get("album")
        or data.get("uploader")
        or "SoundCloud_Album"
    )
    tracks: List[Dict[str, str]] = []
    for idx, entry in enumerate(raw_entries, start=1):
        if not isinstance(entry, dict):
            continue
        track_url = entry.get("url") or entry.get("webpage_url")
        if not track_url:
            continue
        tracks.append({
            "index": str(idx),
            "title": str(entry.get("title") or f"Track {idx}"),
            "url": str(track_url),
        })
    return str(playlist_title), tracks


def filter_tracks_by_range(
    tracks: List[Dict[str, str]],
    track_range: Optional[Tuple[int, int]],
) -> List[Dict[str, str]]:
    """Filter playlist tracks by 1-based inclusive [start, end] range."""
    if track_range is None:
        return tracks
    start, end = track_range
    return [t for t in tracks if start <= int(t["index"]) <= end]


def run_parallel_album(
    ytdlp_cmd: List[str],
    url: str,
    out_dir: Path,
    audio_format: str,
    quality: str,
    jobs: int,
    parallel: int,
    no_subfolder: bool,
    no_archive: bool,
    no_cover: bool,
    cookies_browser: Optional[str],
    has_ffmpeg: bool,
    number_tracks: bool = False,
    track_range: Optional[Tuple[int, int]] = None,
) -> Optional[int]:
    """Download album/playlist (or selected range) tracks concurrently."""
    info("Fetching album track list for parallel download...")
    playlist_title, all_tracks = fetch_playlist_entries(ytdlp_cmd, url, cookies_browser)
    if not all_tracks:
        return None

    total_in_album = len(all_tracks)
    tracks = filter_tracks_by_range(all_tracks, track_range)
    if track_range is not None and not tracks:
        error(
            f"Requested range {track_range[0]}-{track_range[1]} is out of bounds "
            f"(album has {total_in_album} track(s))."
        )
        return 2

    if len(tracks) <= 1 and track_range is None:
        return None

    target_dir = (
        out_dir
        if no_subfolder
        else (out_dir / sanitize_dirname(playlist_title or "SoundCloud_Album"))
    )
    target_dir.mkdir(parents=True, exist_ok=True)
    archive_file = out_dir / ".getsound_archive.txt"

    selected_total = len(tracks)
    width = max(2, len(str(total_in_album)))
    range_label = (
        f" (range {track_range[0]}-{track_range[1]} of {total_in_album})"
        if track_range is not None
        else ""
    )
    info(
        f"Album: {c(playlist_title or 'SoundCloud_Album', '1')} | "
        f"Tracks: {c(str(selected_total), '1')}{range_label} | "
        f"Parallel: {c(str(min(parallel, selected_total)), '1')}"
    )

    if not has_ffmpeg and audio_format != "best":
        warn(
            f"ffmpeg not found; downloading original streams instead of converting to '{audio_format}'."
        )

    failed: List[Tuple[int, str]] = []
    completed = 0
    stop_event = threading.Event()

    def download_one(track: Dict[str, str]) -> Tuple[int, str, int]:
        idx = int(track["index"])
        title = track["title"]
        if stop_event.is_set():
            return idx, title, 130

        info(f"[#{idx:0{width}d}] Downloading: {title}")
        template = (
            f"{idx:0{width}d} - %(title)s.%(ext)s"
            if number_tracks
            else "%(title)s.%(ext)s"
        )
        cmd = build_ytdlp_command(
            ytdlp_cmd=ytdlp_cmd,
            url=track["url"],
            mode="track",
            out_dir=target_dir,
            audio_format=audio_format,
            quality=quality,
            jobs=jobs,
            no_subfolder=True,
            no_archive=no_archive,
            no_cover=no_cover,
            dry_run=False,
            cookies_browser=cookies_browser,
            has_ffmpeg=has_ffmpeg,
            number_tracks=number_tracks,
            custom_template=template,
            archive_path=archive_file,
            quiet=True,
        )
        res = subprocess.run(cmd, check=False)
        return idx, title, res.returncode

    try:
        with concurrent.futures.ThreadPoolExecutor(
            max_workers=min(parallel, selected_total)
        ) as pool:
            futures = [pool.submit(download_one, t) for t in tracks]
            for fut in concurrent.futures.as_completed(futures):
                idx, title, code = fut.result()
                if code == 0:
                    completed += 1
                    success(f"[#{idx:0{width}d}] Saved: {title}")
                else:
                    failed.append((idx, title))
                    warn(f"[#{idx:0{width}d}] Skipped/Failed: {title}")
    except KeyboardInterrupt:
        stop_event.set()
        print()
        warn("Download interrupted by user. Re-run the same command to resume.")
        return 130

    if not failed:
        success(f"All {completed}/{selected_total} tracks saved in: {target_dir}")
        return 0

    warn(
        f"Finished {completed}/{selected_total} tracks "
        f"({len(failed)} failed or unavailable). Saved in: {target_dir}"
    )
    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="getsound",
        description="Download SoundCloud albums, track ranges, or single tracks on Linux.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            '  getsound -a -L "https://soundcloud.com/artist/sets/album" -W ~/Music\n'
            '  getsound -a -n -L "https://soundcloud.com/artist/sets/album" -W ~/Music\n'
            '  getsound -t -L "https://soundcloud.com/artist/track" -W ~/Music/Singles\n'
            '  getsound -f 2 6 -L "https://soundcloud.com/artist/sets/album" -W ~/Music\n'
            '  getsound -a -L "https://soundcloud.com/artist/sets/album" -W ./out -F flac -p 4\n'
            '  getsound -a -L "https://soundcloud.com/artist/sets/album" --dry-run\n'
            "  getsound --check\n"
            "  sudo python3 getsound.py --update\n"
            "  sudo getsound --update ~/Downloads/getsound.py\n"
        ),
    )

    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "-a", "--album",
        action="store_true",
        help="Download the entire album or playlist.",
    )
    mode_group.add_argument(
        "-t", "--track",
        action="store_true",
        help="Download a single track only.",
    )
    mode_group.add_argument(
        "-f", "--from-to",
        dest="track_range",
        nargs=2,
        type=int,
        metavar=("START", "END"),
        help="Download a range of tracks from START to END inclusive (e.g. -f 2 6).",
    )

    parser.add_argument(
        "-L", "--link",
        metavar="URL",
        help="SoundCloud album, playlist, or track URL.",
    )
    parser.add_argument(
        "-W", "--where",
        default=".",
        metavar="DIR",
        help="Destination folder to save downloaded tracks (default: current directory).",
    )
    parser.add_argument(
        "-n", "--number",
        action="store_true",
        help="Prefix downloaded album filenames with track numbers (e.g. '01 - Title.mp3'). Off by default.",
    )
    parser.add_argument(
        "-F", "--format",
        default="mp3",
        choices=SUPPORTED_FORMATS,
        help="Output audio format (default: mp3). Use 'best' to keep original format.",
    )
    parser.add_argument(
        "-q", "--quality",
        default="0",
        metavar="0-9",
        help="Audio quality for conversion (0 = best, 9 = smallest; default: 0).",
    )
    parser.add_argument(
        "-j", "--jobs",
        type=int,
        default=4,
        metavar="N",
        help="Concurrent fragment downloads per track (default: 4).",
    )
    parser.add_argument(
        "-p", "--parallel",
        type=int,
        default=3,
        metavar="N",
        help="Number of tracks to download in parallel for albums/ranges (default: 3; use 1 for sequential).",
    )
    parser.add_argument(
        "--no-subfolder",
        action="store_true",
        help="Save album tracks directly inside -W without creating an album subfolder.",
    )
    parser.add_argument(
        "--no-archive",
        action="store_true",
        help="Disable resume/duplicate tracking (.getsound_archive.txt).",
    )
    parser.add_argument(
        "--no-cover",
        action="store_true",
        help="Do not embed cover art into audio files.",
    )
    parser.add_argument(
        "--cookies",
        metavar="BROWSER",
        help="Load cookies from browser (e.g., firefox, chrome, brave) for private/Go+ tracks.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="List tracks in the album/playlist without downloading.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Check required dependencies (yt-dlp, ffmpeg).",
    )
    parser.add_argument(
        "--install", "--update",
        dest="install_source",
        nargs="?",
        const="__SELF__",
        default=None,
        metavar="FILE",
        help="Replace old getsound with this script or the given FILE path (use with sudo for /usr/local/bin).",
    )
    parser.add_argument(
        "-v", "--version",
        action="version",
        version=f"%(prog)s {VERSION}",
    )
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.install_source is not None:
        return install_or_update(args.install_source)

    if args.check:
        return check_dependencies()

    if not args.link:
        error("Missing SoundCloud URL. Provide one with -L <URL>.")
        print('Example: getsound -a -L "https://soundcloud.com/artist/sets/album" -W ~/Music')
        return 2

    track_range: Optional[Tuple[int, int]] = None
    if args.track_range is not None:
        start, end = args.track_range
        if start < 1 or end < 1:
            error("Track range values for -f must be positive integers (>= 1).")
            return 2
        if start > end:
            error(f"Invalid range for -f: START ({start}) cannot be greater than END ({end}).")
            return 2
        track_range = (start, end)

    url = args.link.strip()
    if not SOUNDCLOUD_RE.match(url):
        warn("The provided URL does not look like a standard SoundCloud link. Attempting anyway...")

    mode = resolve_mode(args.album, args.track, track_range, url)

    ytdlp_cmd = find_ytdlp()
    if not ytdlp_cmd:
        error("yt-dlp is not installed or not in PATH.")
        print_dependency_help(missing_ytdlp=True, missing_ffmpeg=not find_ffmpeg())
        return 1

    has_ffmpeg = find_ffmpeg() is not None
    out_dir = Path(args.where).expanduser().resolve()
    parallel = max(1, args.parallel)

    if not args.dry_run:
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            error(f"Cannot create output directory '{out_dir}': {exc}")
            return 1

    mode_desc = (
        f"RANGE {track_range[0]}-{track_range[1]}"
        if track_range is not None
        else ("ALBUM" if mode == "list" else "TRACK")
    )
    info(
        f"Mode: {c(mode_desc, '1')} | Format: {c(args.format, '1')} | "
        f"Destination: {c(str(out_dir), '1')}"
    )

    # Parallel multi-track download for albums / ranges
    if mode == "list" and parallel > 1 and not args.dry_run:
        parallel_rc = run_parallel_album(
            ytdlp_cmd=ytdlp_cmd,
            url=url,
            out_dir=out_dir,
            audio_format=args.format,
            quality=args.quality,
            jobs=args.jobs,
            parallel=parallel,
            no_subfolder=args.no_subfolder,
            no_archive=args.no_archive,
            no_cover=args.no_cover,
            cookies_browser=args.cookies,
            has_ffmpeg=has_ffmpeg,
            number_tracks=args.number,
            track_range=track_range,
        )
        if parallel_rc is not None:
            return parallel_rc

    cmd = build_ytdlp_command(
        ytdlp_cmd=ytdlp_cmd,
        url=url,
        mode=mode,
        out_dir=out_dir,
        audio_format=args.format,
        quality=args.quality,
        jobs=args.jobs,
        no_subfolder=args.no_subfolder,
        no_archive=args.no_archive,
        no_cover=args.no_cover,
        dry_run=args.dry_run,
        cookies_browser=args.cookies,
        has_ffmpeg=has_ffmpeg,
        number_tracks=args.number,
        track_range=track_range,
    )

    if args.dry_run:
        info("Dry-run enabled — listing tracks without downloading...")

    try:
        result = subprocess.run(cmd, check=False)
    except KeyboardInterrupt:
        print()
        warn("Download interrupted by user. Re-run the same command to resume.")
        return 130

    if result.returncode == 0:
        if args.dry_run:
            success("Track listing complete.")
        else:
            success(f"All downloads finished! Files saved in: {out_dir}")
        return 0

    warn(f"yt-dlp exited with code {result.returncode}. Some tracks may have been skipped or unavailable.")
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
