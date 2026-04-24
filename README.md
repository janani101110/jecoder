# Jecorder 🎥
**Lightweight screen recorder for Windows — small MP4 output, no bloat.**

---

## ⬇️ Download

1. Go to the [**Releases**](../../releases) page
2. Download the latest `Jecorder.exe`
3. Run it — no installation needed

> **Requires:** [FFmpeg](https://ffmpeg.org/download.html) added to your system PATH, or browse to `ffmpeg.exe` inside the app.

---

## Requirements

- Python 3.9+
- FFmpeg installed and added to PATH → https://ffmpeg.org/download.html
- Windows 10/11

---

## Install dependencies

```bash
pip install -r requirements.txt
```

> If pyaudio fails on Windows, install it via:
> ```bash
> pip install pipwin
> pipwin install pyaudio
> ```

---

## Run

```bash
python jecorder.py
```

---

## Features

- Full screen or custom region recording
- System audio capture (microphone/line-in)
- Adjustable FPS (10 / 15 / 24 / 30)
- Quality control via CRF slider (lower = better quality, bigger file)
- FFmpeg H.264 compression — files 5–10x smaller than Snipping Tool
- Live timer with recording indicator
- Activity log
- Auto-saves to ~/Videos with timestamp filename

---

## Build as .exe (optional)

```bash
pip install pyinstaller
pyinstaller --onefile --windowed --icon=icon.ico jecorder.py
```

Your `.exe` will be in the `dist/` folder.

---

## How it works

1. Captures screen frames using `mss` (very fast, low CPU)
2. Writes raw frames to a temp `.avi` file via OpenCV
3. Captures audio simultaneously using `pyaudio`
4. On stop: passes both through FFmpeg → compressed `.mp4`
5. Deletes temp files automatically

---

## Tips for small file sizes

| Goal | Setting |
|------|---------|
| Smallest file | CRF 30–35, 15 FPS |
| Balanced | CRF 23, 15 FPS |
| Best quality | CRF 15–18, 30 FPS |

---

*Built with Python · tkinter · mss · OpenCV · PyAudio · FFmpeg*
