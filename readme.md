# getsound

A fast, lightweight Linux CLI tool for downloading SoundCloud albums, playlists, track ranges, and single tracks using `yt-dlp` and `ffmpeg`.

## Features

* Download full albums/playlists (`-a`), specific track ranges (`-f START END`), or single tracks (`-t`)
* Parallel multi-track downloads (`-p`) for faster album fetching
* Automatic metadata tagging and JPG cover art embedding
* Resume support via `.getsound_archive.txt` (skips already downloaded tracks)
* Keeps original track titles by default, with optional numbering (`-n`)
* UTF-8 safe filename length trimming for Linux filesystems

## Requirements

* Python 3.8+
* `yt-dlp`
* `ffmpeg` (optional, required for audio conversion and cover art embedding)

### Install dependencies

**Arch Linux:**

```bash
sudo pacman -S --needed yt-dlp ffmpeg python-mutagen
```

**Ubuntu / Debian:**

```bash
sudo apt update && sudo apt install -y ffmpeg yt-dlp
```

**Fedora:**

```bash
sudo dnf install ffmpeg yt-dlp
```

## Installation

Install `getsound` system-wide:

```bash
sudo python3 getsound.py --install
```

Check dependencies:

```bash
getsound --check
```

To update later with a newer file:

```bash
sudo getsound --update /path/to/getsound.py
```

## Usage

Download a full album:

```bash
getsound -a -L "https://soundcloud.com/artist/sets/album" -W ~/Music
```

Download an album with track numbers (`01 - Title.mp3`):

```bash
getsound -a -n -L "https://soundcloud.com/artist/sets/album" -W ~/Music
```

Download a single track:

```bash
getsound -t -L "https://soundcloud.com/artist/track" -W ~/Music/Singles
```

Download a specific range of tracks (e.g., tracks 2 to 6):

```bash
getsound -f 2 6 -L "https://soundcloud.com/artist/sets/album" -W ~/Music
```

Download in FLAC format with 4 parallel tracks:

```bash
getsound -a -L "https://soundcloud.com/artist/sets/album" -W ./out -F flac -p 4
```

Preview tracks without downloading:

```bash
getsound -a -L "https://soundcloud.com/artist/sets/album" --dry-run
```

## Options

| Flag | Description |
| :--- | :--- |
| `-a`, `--album` | Download the entire album or playlist |
| `-t`, `--track` | Download a single track only |
| `-f START END`, `--from-to` | Download a range of tracks from `START` to `END` inclusive |
| `-L URL`, `--link` | SoundCloud album, playlist, or track URL |
| `-W DIR`, `--where` | Destination folder (default: current directory) |
| `-n`, `--number` | Prefix album filenames with track numbers (off by default) |
| `-F FORMAT`, `--format` | Output format: `mp3`, `m4a`, `opus`, `flac`, `wav`, `best` (default: `mp3`) |
| `-q 0-9`, `--quality` | Audio conversion quality (`0` = best, `9` = smallest; default: `0`) |
| `-j N`, `--jobs` | Concurrent fragment downloads per track (default: `4`) |
| `-p N`, `--parallel` | Parallel track downloads for albums/ranges (default: `3`) |
| `--no-subfolder` | Save tracks directly inside `-W` without creating an album folder |
| `--no-archive` | Disable `.getsound_archive.txt` tracking (re-download deleted tracks) |
| `--no-cover` | Do not embed cover art |
| `--cookies BROWSER` | Use browser cookies (`firefox`, `chrome`, `brave`, etc.) |
| `--dry-run` | List tracks without downloading |
| `--check` | Check `yt-dlp` and `ffmpeg` availability |
| `--install`, `--update` | Install or update `getsound` |

## Disclaimer & Copyright Notice

This tool is provided for **personal and educational use only**. Users are solely responsible for ensuring they have the right to download any audio content and must respect the intellectual property, copyrights, and Terms of Service of SoundCloud and all content creators. Do not use this tool to distribute or commercially exploit copyrighted audio.

## License

Licensed under the [MIT License](https://www.google.com/search?q=LICENSE).