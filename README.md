# qoqolodownloader

A Python + Selenium script to download check-in/check-out photos and activity photos from the PCF Sparkle Tots Qoqolo school management system.

## User Guide

### Requirements

- **Google Chrome** (or Chromium) must be installed. The application automates Chrome to navigate the Qoqolo website — it will not work without it.

### Download

Download the latest release from the [Releases page](https://github.com/cheokjiade/pcf-sparkletots-qoqolo-photo-downloader/releases/latest).

Each release includes:
- `downloader-windows.exe` — CLI version (Windows)
- `qoqolodownloader-gui-windows.exe` — GUI version (Windows)
- `config.properties` — configuration file (needed for CLI version)
- Linux and macOS builds (untested — see [Platform Support](#platform-support))

### Running the GUI version

1. Download `qoqolodownloader-gui-windows.exe`
2. Double-click to run
3. Fill in your [parent portal](https://pcfsparkletots.qoqolo.com/) login email, password, and child name
4. Select which months/year to download and what content (check-in/out photos, class photos and videos, announcement files)
5. Click **Start Download**
6. Photos are saved to the output folder shown in the app

### Running the CLI version

1. Download both `downloader-windows.exe` and `config.properties` into the same folder
2. Open `config.properties` in a text editor and fill in:
   - `username` — your Qoqolo login email
   - `password` — your Qoqolo password
   - `childname` — your child's name, as shown on the portal. For more than one child, separate the names with commas
   - `signin_months_to_download` — comma-separated months (e.g. `1,2,3` for Jan–Mar)
   - `signin_year_to_download` — the year to download (blank for the current year)
   - `download_checkin` / `download_activities` / `download_attachments` — `yes` or `no`
3. Run `downloader-windows.exe`
4. Files are saved to `{childname}/{year}/` in `checkinout/`, `activities/` and `announcements/`

### Configuration tips

| Setting | Default | Description |
|---|---|---|
| `default_sleep_time` | `3` | Seconds to wait between page actions. Increase if downloads fail due to slow loading. |

### Platform Support

| Platform | Status |
|---|---|
| Windows | Supported |
| Linux | Built but untested |
| macOS | Built but untested |

**macOS users:** The binary is unsigned. macOS Gatekeeper will block it on first run. To allow it:
- Right-click the file > **Open** > **Open**, or
- Run in terminal: `xattr -d com.apple.quarantine ./downloader-macos`

### Known Limitations

- Videos shared as YouTube links are not downloaded. Links in class posts are listed in `activities/links.txt`
- Downloading announcement files marks those announcements as read on the portal
- Portfolio photos are not downloaded
- If a child has a check-in but no check-out for a day, that day may be skipped (logged as an error)
- Downloads may break if Qoqolo changes their page structure

## Building from Source

### Prerequisites

- Python 3.10–3.13
- [Poetry](https://python-poetry.org/docs/#installation)
- Google Chrome (for running, not building)

### Setup

```bash
git clone https://github.com/cheokjiade/pcf-sparkletots-qoqolo-photo-downloader.git
cd pcf-sparkletots-qoqolo-photo-downloader
poetry install
```

### Run directly (without building)

```bash
cd qoqolodownloader
poetry run python downloader.py
```

Or for the GUI:

```bash
cd qoqolodownloader
poetry run python gui.py
```

### Run the tests

Needs Google Chrome. No portal login is used.

```bash
poetry run python -m unittest discover tests
```

### Build executables

Build the CLI version:

```bash
poetry run build
```

Build the GUI version:

```bash
poetry run build-gui
```

Both commands produce a standalone executable in the `dist/` folder.

### Project structure

| File | Description |
|---|---|
| `qoqolodownloader/downloader.py` | Main download logic |
| `qoqolodownloader/gui.py` | GUI wrapper using CustomTkinter |
| `qoqolodownloader/config.properties` | Configuration file |
| `qoqolodownloader/pyinstaller.py` | Build helper for PyInstaller |
| `pyproject.toml` | Project metadata and dependencies |
