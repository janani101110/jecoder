import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import threading
import time
import os
import subprocess
import wave
import datetime
import sys

try:
    import mss
    import cv2
    import numpy as np
    import pyaudio
    from PIL import Image, ImageTk, ImageDraw
except ImportError as e:
    print(f"Missing dependency: {e}")
    print("Run: pip install mss opencv-python pyaudio numpy pillow")
    sys.exit(1)

# ─── Logo loader ──────────────────────────────────────────────────────────────
# Place your logo PNG in the same folder as jecorder.py and name it logo.png
# It will be auto-resized. If not found, a simple fallback placeholder is used.

LOGO_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logo.png")

def _resource_path(relative):
    """Get absolute path — works for both script and PyInstaller bundle."""
    if hasattr(sys, "_MEIPASS"):
        # PyInstaller extracts bundled files to a temp folder (_MEIPASS)
        return os.path.join(sys._MEIPASS, relative)
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), relative)

LOGO_PATH = _resource_path("logo.png")

def load_logo(size=64):
    if os.path.exists(LOGO_PATH):
        img = Image.open(LOGO_PATH).convert("RGBA")
        img = img.resize((size, size), Image.LANCZOS)
        return img
    # Fallback: plain purple square with "J"
    img  = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([0, 0, size-1, size-1], radius=size//5, fill="#6c63ff")
    draw.text((size//2 - 7, size//2 - 10), "J", fill="#ffffff")
    return img


# ─── Constants ────────────────────────────────────────────────────────────────

APP_NAME    = "Jecorder"
VERSION     = "1.0.0"
BG          = "#0d0f14"
BG2         = "#13161e"
BG3         = "#1a1e2a"
ACCENT      = "#6c63ff"
ACCENT2     = "#a78bfa"
RED         = "#ef4444"
GREEN       = "#22c55e"
TEXT        = "#f0f0ff"
TEXT_MUTED  = "#8888aa"
FONT_TITLE  = ("Segoe UI", 22, "bold")
FONT_LABEL  = ("Segoe UI", 10)
FONT_SMALL  = ("Segoe UI", 9)
FONT_MONO   = ("Consolas", 10)


# ─── FFmpeg detection ─────────────────────────────────────────────────────────

# Common Windows install locations to check automatically
_FFMPEG_CANDIDATES = [
    r"C:\ffmpeg\bin\ffmpeg.exe",
    r"C:\Program Files\ffmpeg\bin\ffmpeg.exe",
    r"C:\Program Files (x86)\ffmpeg\bin\ffmpeg.exe",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "ffmpeg.exe"),
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "ffmpeg", "bin", "ffmpeg.exe"),
]

def find_ffmpeg():
    """Return path to ffmpeg.exe or None if not found."""
    # 1. Check if it's on PATH
    try:
        result = subprocess.run(
            ["ffmpeg", "-version"],
            capture_output=True, timeout=5
        )
        if result.returncode == 0:
            return "ffmpeg"
    except Exception:
        pass
    # 2. Check common install locations
    for path in _FFMPEG_CANDIDATES:
        if os.path.isfile(path):
            return path
    return None

FFMPEG_PATH = find_ffmpeg()


# ─── Audio Recorder ───────────────────────────────────────────────────────────

class AudioRecorder:
    def __init__(self):
        self.frames   = []
        self.running  = False
        self.rate     = 44100
        self.chunk    = 1024
        self.channels = 2
        self._thread  = None

    def start(self):
        self.frames  = []
        self.running = True
        self._thread = threading.Thread(target=self._record, daemon=True)
        self._thread.start()

    def _record(self):
        try:
            import soundcard as sc
            mic = sc.default_microphone()
            # Use loopback=True to capture system audio output
            speaker = sc.default_speaker()
            with sc.get_microphone(speaker.id, include_loopback=True).recorder(
                samplerate=self.rate, channels=self.channels
            ) as recorder:
                while self.running:
                    data = recorder.record(numframes=self.chunk)
                    self.frames.append(data)
        except Exception as e:
            print(f"Audio capture error: {e}")
            # Fallback to plain microphone via pyaudio
            self._record_mic_fallback()

    def _record_mic_fallback(self):
        try:
            pa     = pyaudio.PyAudio()
            stream = pa.open(
                format=pyaudio.paInt16,
                channels=self.channels,
                rate=self.rate,
                input=True,
                frames_per_buffer=self.chunk
            )
            print("Audio: falling back to microphone input")
            while self.running:
                try:
                    data = stream.read(self.chunk, exception_on_overflow=False)
                    # Convert raw bytes to float32 numpy array to match soundcard format
                    arr = np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0
                    arr = arr.reshape(-1, self.channels) if self.channels > 1 else arr.reshape(-1, 1)
                    self.frames.append(arr)
                except Exception:
                    break
            stream.stop_stream()
            stream.close()
            pa.terminate()
        except Exception as e:
            print(f"Mic fallback error: {e}")

    def stop(self, path):
        self.running = False
        if self._thread:
            self._thread.join(timeout=3)
        if not self.frames:
            return False
        try:
            import soundfile as sf
            import numpy as np
            audio = np.concatenate(self.frames, axis=0)
            sf.write(path, audio, self.rate)
            return True
        except Exception as e:
            print(f"Audio save error: {e}")
            return False


# ─── Screen Recorder ──────────────────────────────────────────────────────────

class ScreenRecorder:
    def __init__(self, fps=15, region=None, crf=23):
        self.fps     = fps
        self.region  = region  # {"top":0,"left":0,"width":W,"height":H} or None
        self.crf     = crf
        self.running = False
        self.audio   = AudioRecorder()
        self._thread = None

    def start(self, raw_path):
        self.raw_path = raw_path
        self.running  = True
        self._thread  = threading.Thread(target=self._capture, args=(raw_path,), daemon=True)
        self._thread.start()
        self.audio.start()

    def _capture(self, raw_path):
        with mss.mss() as sct:
            mon = self.region or sct.monitors[1]
            w, h = mon["width"], mon["height"]
            fourcc = cv2.VideoWriter_fourcc(*"mp4v")
            out    = cv2.VideoWriter(raw_path, fourcc, self.fps, (w, h))
            delay  = 1.0 / self.fps
            while self.running:
                t0  = time.time()
                img = sct.grab(mon)
                frame = cv2.cvtColor(np.array(img), cv2.COLOR_BGRA2BGR)
                out.write(frame)
                elapsed = time.time() - t0
                if elapsed < delay:
                    time.sleep(delay - elapsed)
            out.release()

    def stop(self, raw_path, final_path, audio_path, ffmpeg_path=None):
        self.running = False
        if self._thread:
            self._thread.join(timeout=5)
        has_audio = self.audio.stop(audio_path)
        self._fallback_path = None
        self._compress(raw_path, final_path, audio_path if has_audio else None, ffmpeg_path)

    def _compress(self, raw_path, final_path, audio_path=None, ffmpeg_path=None):
        if not os.path.exists(raw_path):
            return

        exe = ffmpeg_path or FFMPEG_PATH
        if not exe:
            # No FFmpeg — keep the raw AVI so the user doesn't lose the recording
            fallback = final_path.replace(".mp4", "_raw.avi")
            try:
                os.rename(raw_path, fallback)
            except Exception:
                fallback = raw_path
            print(f"FFmpeg not found. Raw recording saved as: {fallback}")
            self._fallback_path = fallback
            return

        if audio_path and os.path.exists(audio_path):
            cmd = [
                exe, "-y",
                "-i", raw_path,
                "-i", audio_path,
                "-c:v", "libx264",
                "-crf", str(self.crf),
                "-preset", "fast",
                "-c:a", "aac",
                "-b:a", "128k",
                "-movflags", "+faststart",
                final_path
            ]
        else:
            cmd = [
                exe, "-y",
                "-i", raw_path,
                "-c:v", "libx264",
                "-crf", str(self.crf),
                "-preset", "fast",
                "-movflags", "+faststart",
                final_path
            ]
        try:
            result = subprocess.run(cmd, capture_output=True, timeout=300)
            if result.returncode != 0:
                # FFmpeg ran but failed — keep raw AVI
                fallback = final_path.replace(".mp4", "_raw.avi")
                os.rename(raw_path, fallback)
                self._fallback_path = fallback
                print(f"FFmpeg failed. Raw saved as: {fallback}")
                print(result.stderr.decode(errors="ignore"))
                return
        except FileNotFoundError:
            fallback = final_path.replace(".mp4", "_raw.avi")
            try:
                os.rename(raw_path, fallback)
            except Exception:
                fallback = raw_path
            self._fallback_path = fallback
            print(f"FFmpeg not found. Raw recording saved as: {fallback}")
            return
        except Exception as e:
            print(f"FFmpeg error: {e}")
        finally:
            for f in [raw_path, audio_path]:
                if f and os.path.exists(f):
                    try:
                        os.remove(f)
                    except Exception:
                        pass





# ─── Main GUI ─────────────────────────────────────────────────────────────────

class JecorderApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_NAME)
        self.resizable(False, False)
        self.configure(bg=BG)

        # State
        self.recorder   = None
        self.recording  = False
        self.start_time = None
        self.timer_job  = None
        self.save_dir   = os.path.expanduser("~/Videos")
        self.fps_var    = tk.IntVar(value=15)
        self.crf_var    = tk.IntVar(value=23)
        self.mode_var   = tk.StringVar(value="fullscreen")
        self.ffmpeg_path = FFMPEG_PATH  # may be None if not found

        # Window icon
        self._logo_img = ImageTk.PhotoImage(load_logo(64))
        self.iconphoto(True, self._logo_img)

        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ── UI Construction ──────────────────────────────────────────────────────

    def _build_ui(self):
        # ── Header ──
        hdr = tk.Frame(self, bg=BG, pady=18)
        hdr.pack(fill="x", padx=24)

        logo_small = ImageTk.PhotoImage(load_logo(72))
        self._logo_small = logo_small
        tk.Label(hdr, image=logo_small, bg=BG).pack(side="left")

        title_frame = tk.Frame(hdr, bg=BG)
        title_frame.pack(side="left", padx=12)
        tk.Label(title_frame, text=APP_NAME, font=FONT_TITLE,
                 fg=TEXT, bg=BG).pack(anchor="w")
        tk.Label(title_frame, text=f"Lightweight screen recorder  v{VERSION}",
                 font=FONT_SMALL, fg=TEXT_MUTED, bg=BG).pack(anchor="w")

        # ── Separator ──
        tk.Frame(self, bg=BG3, height=1).pack(fill="x")

        # ── Main body ──
        body = tk.Frame(self, bg=BG, padx=24, pady=16)
        body.pack(fill="both")

        # Recording mode
        self._section(body, "Recording mode")
        mode_row = tk.Frame(body, bg=BG)
        mode_row.pack(fill="x", pady=(4, 12))
        for label, val in [("Full screen", "fullscreen"), ("Custom region", "region")]:
            rb = tk.Radiobutton(mode_row, text=label, variable=self.mode_var,
                                value=val, bg=BG, fg=TEXT, selectcolor=BG3,
                                activebackground=BG, activeforeground=ACCENT2,
                                font=FONT_LABEL, cursor="hand2",
                                command=self._on_mode_change)
            rb.pack(side="left", padx=(0, 20))

        self.region_btn = tk.Button(mode_row, text="Select region",
                                    bg=BG3, fg=TEXT_MUTED, relief="flat",
                                    font=FONT_SMALL, padx=10, pady=4,
                                    cursor="hand2", state="disabled",
                                    command=self._select_region)
        self.region_btn.pack(side="left")
        self.region_label = tk.Label(mode_row, text="", fg=ACCENT2,
                                     bg=BG, font=FONT_SMALL)
        self.region_label.pack(side="left", padx=8)
        self._region = None

        # Settings row
        self._section(body, "Settings")
        settings = tk.Frame(body, bg=BG)
        settings.pack(fill="x", pady=(4, 12))

        # FPS
        fps_f = tk.Frame(settings, bg=BG2, padx=14, pady=10)
        fps_f.pack(side="left", fill="y", padx=(0, 10))
        tk.Label(fps_f, text="Frame rate", fg=TEXT_MUTED, bg=BG2,
                 font=FONT_SMALL).pack(anchor="w")
        fps_row = tk.Frame(fps_f, bg=BG2)
        fps_row.pack(fill="x", pady=(4, 0))
        for f in [10, 15, 24, 30]:
            sel = f == 15
            b = tk.Button(fps_row, text=str(f), bg=ACCENT if sel else BG3,
                          fg=TEXT, relief="flat", font=FONT_SMALL,
                          padx=8, pady=3, cursor="hand2",
                          command=lambda v=f: self._set_fps(v))
            b.pack(side="left", padx=2)

        # Quality
        q_f = tk.Frame(settings, bg=BG2, padx=14, pady=10)
        q_f.pack(side="left", fill="y", padx=(0, 10))
        tk.Label(q_f, text="Quality (CRF — lower = better)", fg=TEXT_MUTED,
                 bg=BG2, font=FONT_SMALL).pack(anchor="w")
        self.crf_label = tk.Label(q_f, text="23  (balanced)", fg=ACCENT2,
                                  bg=BG2, font=FONT_LABEL)
        self.crf_label.pack(anchor="w")
        crf_sl = tk.Scale(q_f, from_=15, to=35, orient="horizontal",
                          variable=self.crf_var, bg=BG2, fg=TEXT,
                          highlightthickness=0, troughcolor=BG3,
                          activebackground=ACCENT, length=160,
                          command=self._on_crf)
        crf_sl.pack()

        # Output folder
        out_f = tk.Frame(settings, bg=BG2, padx=14, pady=10)
        out_f.pack(side="left", fill="both", expand=True)
        tk.Label(out_f, text="Save to", fg=TEXT_MUTED, bg=BG2,
                 font=FONT_SMALL).pack(anchor="w")
        self.dir_label = tk.Label(out_f, text=self._short_path(self.save_dir),
                                  fg=TEXT, bg=BG2, font=FONT_SMALL,
                                  wraplength=180, justify="left")
        self.dir_label.pack(anchor="w", pady=(2, 6))
        tk.Button(out_f, text="Browse…", bg=BG3, fg=TEXT_MUTED,
                  relief="flat", font=FONT_SMALL, padx=8, pady=3,
                  cursor="hand2", command=self._browse).pack(anchor="w")

        # ── Timer display ──
        tk.Frame(self, bg=BG3, height=1).pack(fill="x")
        timer_frame = tk.Frame(self, bg=BG2, pady=14)
        timer_frame.pack(fill="x")
        self.rec_dot = tk.Label(timer_frame, text="●", fg=BG3, bg=BG2,
                                font=("Segoe UI", 14))
        self.rec_dot.pack(side="left", padx=(24, 6))
        self.timer_label = tk.Label(timer_frame, text="00:00:00",
                                    font=("Consolas", 28, "bold"),
                                    fg=TEXT, bg=BG2)
        self.timer_label.pack(side="left")
        self.status_label = tk.Label(timer_frame, text="Ready",
                                     fg=TEXT_MUTED, bg=BG2, font=FONT_SMALL)
        self.status_label.pack(side="left", padx=16)

        # ── Buttons ──
        tk.Frame(self, bg=BG3, height=1).pack(fill="x")
        btn_row = tk.Frame(self, bg=BG, pady=20, padx=24)
        btn_row.pack(fill="x")

        self.rec_btn = tk.Button(btn_row, text="⏺  Start recording",
                                 bg=ACCENT, fg=TEXT, relief="flat",
                                 font=("Segoe UI", 12, "bold"),
                                 padx=24, pady=10, cursor="hand2",
                                 command=self._toggle_recording)
        self.rec_btn.pack(side="left")

        self.stop_btn = tk.Button(btn_row, text="⏹  Stop & save",
                                  bg=BG3, fg=TEXT_MUTED, relief="flat",
                                  font=("Segoe UI", 12, "bold"),
                                  padx=24, pady=10, cursor="hand2",
                                  state="disabled", command=self._stop_recording)
        self.stop_btn.pack(side="left", padx=12)

        tk.Label(btn_row, text=f"Output saved as .mp4 · compressed with FFmpeg",
                 fg=TEXT_MUTED, bg=BG, font=FONT_SMALL).pack(side="right")

        # ── FFmpeg path ──
        tk.Frame(self, bg=BG3, height=1).pack(fill="x")
        ffmpeg_row = tk.Frame(self, bg=BG2, padx=24, pady=8)
        ffmpeg_row.pack(fill="x")
        tk.Label(ffmpeg_row, text="FFmpeg:", fg=TEXT_MUTED, bg=BG2,
                 font=FONT_SMALL).pack(side="left")
        self.ffmpeg_label = tk.Label(
            ffmpeg_row,
            text=self.ffmpeg_path if self.ffmpeg_path else "Not found — click Browse",
            fg=GREEN if self.ffmpeg_path else RED,
            bg=BG2, font=FONT_SMALL
        )
        self.ffmpeg_label.pack(side="left", padx=8)
        tk.Button(ffmpeg_row, text="Browse…", bg=BG3, fg=TEXT_MUTED,
                  relief="flat", font=FONT_SMALL, padx=8, pady=3,
                  cursor="hand2", command=self._browse_ffmpeg).pack(side="left")

        # ── Log ──
        log_frame = tk.Frame(self, bg=BG)
        log_frame.pack(fill="x", padx=24, pady=(0, 16))
        tk.Label(log_frame, text="Activity log", fg=TEXT_MUTED, bg=BG,
                 font=FONT_SMALL).pack(anchor="w")
        self.log = tk.Text(log_frame, height=5, bg=BG2, fg=TEXT_MUTED,
                           font=FONT_MONO, relief="flat", state="disabled",
                           wrap="word", insertbackground=TEXT)
        self.log.pack(fill="x", pady=(4, 0))

        if self.ffmpeg_path:
            self._log(f"Jecorder {VERSION} ready. FFmpeg found: {self.ffmpeg_path}")
        else:
            self._log(f"Jecorder {VERSION} ready. FFmpeg NOT found — use Browse to locate ffmpeg.exe")

    def _section(self, parent, text):
        f = tk.Frame(parent, bg=BG)
        f.pack(fill="x", pady=(8, 0))
        tk.Label(f, text=text.upper(), fg=ACCENT2, bg=BG,
                 font=("Segoe UI", 8, "bold")).pack(side="left")
        tk.Frame(f, bg=BG3, height=1).pack(side="left", fill="x",
                                            expand=True, padx=(8, 0), pady=6)

    # ── Helpers ──────────────────────────────────────────────────────────────

    def _short_path(self, p):
        home = os.path.expanduser("~")
        return p.replace(home, "~") if p.startswith(home) else p

    def _log(self, msg):
        self.log.configure(state="normal")
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        self.log.insert("end", f"[{ts}]  {msg}\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _set_fps(self, v):
        self.fps_var.set(v)

    def _on_crf(self, v):
        val = int(v)
        if val <= 18:
            q = "high quality"
        elif val <= 24:
            q = "balanced"
        elif val <= 28:
            q = "smaller file"
        else:
            q = "smallest file"
        self.crf_label.config(text=f"{val}  ({q})")

    def _on_mode_change(self):
        if self.mode_var.get() == "region":
            self.region_btn.config(state="normal", fg=TEXT)
        else:
            self.region_btn.config(state="disabled", fg=TEXT_MUTED)
            self._region = None
            self.region_label.config(text="")

    def _select_region(self):
        self._log("Click and drag to select a region — close the selector window when done.")
        # Simple region selector using a fullscreen transparent window
        sel = tk.Toplevel(self)
        sel.attributes("-fullscreen", True)
        sel.attributes("-alpha", 0.3)
        sel.configure(bg="black")
        sel.attributes("-topmost", True)

        canvas = tk.Canvas(sel, cursor="cross", bg="black",
                           highlightthickness=0)
        canvas.pack(fill="both", expand=True)

        state = {"start": None, "rect": None}

        def on_press(e):
            state["start"] = (e.x, e.y)
            if state["rect"]:
                canvas.delete(state["rect"])

        def on_drag(e):
            if state["start"]:
                if state["rect"]:
                    canvas.delete(state["rect"])
                x0, y0 = state["start"]
                state["rect"] = canvas.create_rectangle(
                    x0, y0, e.x, e.y, outline="#6c63ff", width=2)

        def on_release(e):
            if state["start"]:
                x0, y0 = state["start"]
                x1, y1 = e.x, e.y
                left   = min(x0, x1)
                top    = min(y0, y1)
                width  = abs(x1 - x0)
                height = abs(y1 - y0)
                if width > 10 and height > 10:
                    self._region = {"left": left, "top": top,
                                    "width": width, "height": height}
                    self.region_label.config(
                        text=f"{width}×{height} @ ({left},{top})")
                    self._log(f"Region selected: {width}×{height}")
                sel.destroy()

        canvas.bind("<ButtonPress-1>", on_press)
        canvas.bind("<B1-Motion>", on_drag)
        canvas.bind("<ButtonRelease-1>", on_release)
        canvas.bind("<Escape>", lambda e: sel.destroy())

    def _browse_ffmpeg(self):
        path = filedialog.askopenfilename(
            title="Locate ffmpeg.exe",
            filetypes=[("FFmpeg executable", "ffmpeg.exe"), ("All files", "*.*")]
        )
        if path and os.path.isfile(path):
            self.ffmpeg_path = path
            self.ffmpeg_label.config(text=path, fg=GREEN)
            self._log(f"FFmpeg set to: {path}")

    def _browse(self):
        d = filedialog.askdirectory(initialdir=self.save_dir)
        if d:
            self.save_dir = d
            self.dir_label.config(text=self._short_path(d))

    # ── Recording control ────────────────────────────────────────────────────

    def _toggle_recording(self):
        if not self.recording:
            self._start_recording()

    def _start_recording(self):
        if self.mode_var.get() == "region" and not self._region:
            messagebox.showwarning("No region", "Please select a region first.")
            return

        os.makedirs(self.save_dir, exist_ok=True)
        ts        = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        self._raw = os.path.join(self.save_dir, f"_raw_{ts}.avi")
        self._aud = os.path.join(self.save_dir, f"_aud_{ts}.wav")
        self._out = os.path.join(self.save_dir, f"Jecorder_{ts}.mp4")

        self.recorder = ScreenRecorder(
            fps    = self.fps_var.get(),
            region = self._region,
            crf    = self.crf_var.get()
        )
        self.recorder.start(self._raw)

        self.recording  = True
        self.start_time = time.time()
        self._update_timer()
        self._blink()

        self.rec_btn.config(bg=BG3, fg=TEXT_MUTED, state="disabled")
        self.stop_btn.config(bg=RED, fg=TEXT, state="normal")
        self.status_label.config(text="Recording…", fg=RED)
        self._log(f"Recording started → {os.path.basename(self._out)}")

    def _stop_recording(self):
        if not self.recording:
            return
        self.recording = False
        if self.timer_job:
            self.after_cancel(self.timer_job)

        self.stop_btn.config(state="disabled", bg=BG3, fg=TEXT_MUTED)
        self.status_label.config(text="Compressing…", fg=ACCENT2)
        self.rec_dot.config(fg=BG3)
        self._log("Stopping capture and compressing with FFmpeg…")

        threading.Thread(target=self._finish, daemon=True).start()

    def _finish(self):
        self.recorder.stop(self._raw, self._out, self._aud, self.ffmpeg_path)
        fallback = getattr(self.recorder, "_fallback_path", None)
        saved = fallback if fallback else self._out
        size = ""
        if os.path.exists(saved):
            kb = os.path.getsize(saved) / 1024
            size = f"{kb:.0f} KB" if kb < 1024 else f"{kb/1024:.1f} MB"
        self.after(0, self._on_done, size, saved, bool(fallback))

    def _on_done(self, size, saved_path, is_fallback=False):
        self.rec_btn.config(bg=ACCENT, fg=TEXT, state="normal")
        self.timer_label.config(text="00:00:00")
        if is_fallback:
            self.status_label.config(text="Saved (AVI — FFmpeg missing)", fg=ACCENT2)
            self._log(f"FFmpeg not found. Raw AVI saved: {os.path.basename(saved_path)} ({size})")
            messagebox.showwarning(
                "FFmpeg not found",
                f"Recording saved as uncompressed AVI (FFmpeg is missing).\n\n"
                f"{saved_path}\n\nSize: {size}\n\n"
                f"To get compressed MP4s:\n"
                f"1. Download FFmpeg from ffmpeg.org\n"
                f"2. Use the Browse button next to FFmpeg in the app\n"
                f"   OR add ffmpeg.exe to your system PATH"
            )
        else:
            self.status_label.config(text="Saved!", fg=GREEN)
            msg = f"Saved: {os.path.basename(saved_path)}"
            if size:
                msg += f"  ({size})"
            self._log(msg)
            messagebox.showinfo("Saved", f"Recording saved!\n\n{saved_path}\n\nFile size: {size}")

    # ── Timer & blink ────────────────────────────────────────────────────────

    def _update_timer(self):
        if not self.recording:
            return
        elapsed = int(time.time() - self.start_time)
        h = elapsed // 3600
        m = (elapsed % 3600) // 60
        s = elapsed % 60
        self.timer_label.config(text=f"{h:02d}:{m:02d}:{s:02d}")
        self.timer_job = self.after(1000, self._update_timer)

    def _blink(self):
        if not self.recording:
            return
        current = self.rec_dot.cget("fg")
        self.rec_dot.config(fg=RED if current == BG3 else BG3)
        self.after(600, self._blink)

    # ── Close ─────────────────────────────────────────────────────────────────

    def _on_close(self):
        if self.recording:
            if messagebox.askyesno("Stop recording?",
                                   "A recording is in progress. Stop and exit?"):
                self._stop_recording()
                self.after(2000, self.destroy)
        else:
            self.destroy()


# ─── Entry point ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    app = JecorderApp()
    app.mainloop()