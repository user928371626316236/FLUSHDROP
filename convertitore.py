#!/usr/bin/env python3
"""ConvertiTutto: convertitore universale di file con GUI."""
import importlib
import importlib.util
import os
import queue
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)
WIN = os.name == "nt"
NOWIN = subprocess.CREATE_NO_WINDOW if WIN else 0
PACKAGES = {"customtkinter": "customtkinter", "PIL": "pillow>=11.3",
            "pillow_heif": "pillow-heif", "imageio_ffmpeg": "imageio-ffmpeg"}


# ---------------- Bootstrap ----------------
def missing_packages():
    missing = [pkg for mod, pkg in PACKAGES.items() if importlib.util.find_spec(mod) is None]
    if "pillow>=11.3" not in missing:  # AVIF richiede Pillow 11.3 o successivo
        try:
            from importlib.metadata import version
            if tuple(int(x) for x in version("pillow").split(".")[:2]) < (11, 3):
                missing.append("pillow>=11.3")
        except Exception:
            pass
    return missing


def install_missing():
    """Installa i pacchetti mancanti e restituisce gli errori in forma leggibile."""
    errors = []
    if FROZEN:  # nell'exe non si usa mai pip
        return errors
    for pkg in missing_packages():
        try:
            print(f"Installazione di {pkg}...", flush=True)
            subprocess.check_call([sys.executable, "-m", "pip", "install", pkg],
                                  timeout=600, creationflags=NOWIN)
        except Exception as exc:
            errors.append(f"{pkg}: installazione fallita ({exc}). Controlla rete e permessi, "
                          f"oppure esegui: python -m pip install --user \"{pkg}\"")
    importlib.invalidate_caches()
    return errors


BOOT_ERRORS = install_missing()
try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    import customtkinter as ctk
except ImportError as exc:
    message = "Impossibile avviare la GUI:\n" + "\n".join(BOOT_ERRORS or [str(exc)])
    print(message)
    try:
        from tkinter import messagebox
        messagebox.showerror("ConvertiTutto", message)
    except Exception:
        pass
    sys.exit(1)

# ---------------- Formati e rilevamento ----------------
EXT = {
    "Immagini": {".heic", ".heif", ".webp", ".avif", ".bmp", ".tiff", ".tif"},
    "Video": {".mov", ".mkv", ".avi", ".webm"},
    "Audio": {".wav", ".m4a", ".flac", ".ogg", ".aac"},
    "Documenti": {".doc", ".docx", ".odt", ".rtf", ".ppt", ".pptx"},
}
TARGETS = {"Immagini": ("PNG", "JPG"), "Video": ("MP4",),
           "Audio": ("MP3", "WAV"), "Documenti": ("PDF",)}
VIDEO_PRESETS = {"Alta qualità": ("slow", "18"), "Bilanciata": ("medium", "23"),
                 "Leggera": ("veryfast", "28")}


def category(path):
    return next((c for c, exts in EXT.items() if path.suffix.lower() in exts), None)


def find_soffice():
    candidates = [shutil.which("soffice"), shutil.which("libreoffice"),
                  "/Applications/LibreOffice.app/Contents/MacOS/soffice"]
    for var in ("PROGRAMFILES", "PROGRAMFILES(X86)"):
        if os.environ.get(var):
            candidates.append(os.path.join(os.environ[var], "LibreOffice", "program", "soffice.exe"))
    return next((c for c in candidates if c and os.path.isfile(c)), None)


def has_com(name):
    if not WIN:
        return False
    try:
        import winreg
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, name + r"\CLSID"))
        return True
    except OSError:
        return False


def detect():
    d = {"pil": False, "heif": False, "avif": False, "ffmpeg": None,
         "soffice": find_soffice(), "word": has_com("Word.Application"),
         "ppt": has_com("PowerPoint.Application")}
    try:
        from PIL import features
        d["pil"] = True
        d["avif"] = bool(features.check("avif"))
    except Exception:
        pass
    try:
        from pillow_heif import register_heif_opener
        register_heif_opener()
        d["heif"] = True
    except Exception:
        pass
    try:
        import imageio_ffmpeg
        d["ffmpeg"] = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        d["ffmpeg"] = shutil.which("ffmpeg")
    return d


def status_report(d):
    images = "ATTIVE" if d["pil"] and d["heif"] and d["avif"] else \
        "PARZIALI" if d["pil"] else "NON DISPONIBILI"
    media = "ATTIVI" if d["ffmpeg"] else "NON DISPONIBILI"
    docs = "ATTIVI" if d["soffice"] or (d["word"] and d["ppt"]) else \
        "PARZIALI" if d["word"] or d["ppt"] else "NON DISPONIBILI"
    lines = [f"Immagini: {images}",
             f"  HEIC/HEIF: {'sì' if d['heif'] else 'no (pillow-heif)'}",
             f"  AVIF: {'sì' if d['avif'] else 'no (pillow>=11.3)'}",
             f"Video: {media}", f"Audio: {media}", f"Documenti: {docs}",
             f"  LibreOffice: {d['soffice'] or 'non trovato'}",
             f"  Word: {'sì' if d['word'] else 'no'}   PowerPoint: {'sì' if d['ppt'] else 'no'}"]
    if docs != "ATTIVI":
        lines.append("\nPer abilitare tutti i documenti installa LibreOffice "
                     "(libreoffice.org), poi premi Riprova.")
    if not d["ffmpeg"]:
        lines.append("\nPer video e audio installa imageio-ffmpeg o ffmpeg.")
    if FROZEN:
        lines.append("\nVersione exe: i pacchetti Python non si installano a runtime.")
    return "\n".join(lines + [""] + BOOT_ERRORS)


# ---------------- Conversione ----------------
class Cancelled(Exception):
    pass


def kill_tree(proc):
    try:
        if WIN:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                           capture_output=True, creationflags=NOWIN)
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except OSError:
        proc.kill()
    proc.wait()


def run(cmd, cancel, env=None):
    with tempfile.TemporaryFile() as err:
        proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=err, env=env, creationflags=NOWIN,
                                start_new_session=not WIN)
        while proc.poll() is None:
            if cancel.wait(0.2):
                kill_tree(proc)
                raise Cancelled
        if proc.returncode:
            err.seek(0)
            raise RuntimeError(err.read().decode(errors="replace").strip()[-600:]
                               or f"codice di uscita {proc.returncode}")


def convert_image(src, dst, o):
    from PIL import Image, ImageOps
    with Image.open(src) as original:
        img = ImageOps.exif_transpose(original)
        exif = img.getexif()
        icc = img.info.get("icc_profile") if img.mode in ("RGB", "RGBA") else None
        img.info.pop("exif", None)
        img.info.pop("xmp", None)
        if img.mode == "I" or img.mode.startswith("I;16"):
            img = img.point(lambda v: v * (1 / 256)).convert("L")
        alpha = "A" in img.mode or "transparency" in img.info
        img = img.convert("RGBA" if alpha else "RGB")
        if o["size"]:
            img.thumbnail((o["size"], o["size"]), Image.Resampling.LANCZOS)
        kwargs = {"icc_profile": icc} if icc else {}
        if o["exif"] and len(exif):
            kwargs["exif"] = exif.tobytes()
        if dst.suffix == ".jpg":
            if alpha:
                background = Image.new("RGB", img.size, "white")
                background.paste(img, mask=img.getchannel("A"))
                img = background
            kwargs["quality"] = o["quality"]
        fmt = "JPEG" if dst.suffix == ".jpg" else "PNG"
        try:
            img.save(dst, fmt, **kwargs)
        except ValueError:  # EXIF troppo grande per il formato
            kwargs.pop("exif", None)
            img.save(dst, fmt, **kwargs)


def convert_media(src, dst, o, ffmpeg, cancel):
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", str(src)]
    if dst.suffix == ".mp4":
        preset, crf = VIDEO_PRESETS[o["preset"]]
        cmd += ["-map", "0:V:0", "-map", "0:a?", "-c:v", "libx264", "-preset", preset,
                "-crf", crf, "-pix_fmt", "yuv420p", "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2",
                "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"]
    elif dst.suffix == ".mp3":
        cmd += ["-vn", "-c:a", "libmp3lame", "-b:a", o["bitrate"]]
    else:
        cmd += ["-vn", "-c:a", "pcm_s16le"]
    run(cmd + [str(dst)], cancel)


WORD_PS = """$ErrorActionPreference='Stop'
$a=New-Object -ComObject Word.Application
try { $a.DisplayAlerts=0; $a.AutomationSecurity=3
  $d=$a.Documents.Open($env:SRC,$false,$true)
  $d.ExportAsFixedFormat($env:DST,17); $d.Close($false) } finally { $a.Quit() }"""
PPT_PS = """$ErrorActionPreference='Stop'
$a=New-Object -ComObject PowerPoint.Application
try { $a.AutomationSecurity=3
  $p=$a.Presentations.Open($env:SRC,-1,0,0); $p.SaveAs($env:DST,32); $p.Close() }
finally { if ($a.Presentations.Count -eq 0) { $a.Quit() } }"""


def convert_document(src, dst, d, cancel):
    if d["soffice"]:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
            run([d["soffice"], f"-env:UserInstallation={Path(profile).as_uri()}", "--headless",
                 "--convert-to", "pdf", "--outdir", str(dst.parent), str(src)], cancel)
        produced = dst.parent / (src.stem + ".pdf")
        if produced != dst and produced.exists():
            produced.replace(dst)
    else:
        script = PPT_PS if src.suffix.lower() in (".ppt", ".pptx") else WORD_PS
        env = dict(os.environ, SRC=str(src), DST=str(dst))
        run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], cancel, env)


def available(cat, src, d):
    ext = src.suffix.lower()
    if cat == "Immagini":
        if ext in (".heic", ".heif"):
            return d["pil"] and d["heif"]
        return d["pil"] and (ext != ".avif" or d["avif"])
    if cat == "Documenti":
        return bool(d["soffice"] or d["ppt" if ext in (".ppt", ".pptx") else "word"])
    return bool(d["ffmpeg"])


def target_for(src, choice):
    cat = category(src)
    if choice != "Auto":
        return choice if choice in TARGETS[cat] else None
    if cat == "Immagini":
        return "PNG" if src.suffix.lower() in (".webp", ".bmp", ".avif") else "JPG"
    return TARGETS[cat][0]


def unique_path(folder, stem, suffix):
    path, n = folder / (stem + suffix), 1
    while path.exists():
        path, n = folder / f"{stem} ({n}){suffix}", n + 1
    return path


def worker(jobs, out, o, deps, cancel, events):
    for done, (i, src, rel) in enumerate(jobs, 1):
        if cancel.is_set():
            break
        cat = category(src)
        if not cat:
            events.put(("status", i, "Non supportato", ""))
        else:
            target = target_for(src, o["target"])
            if not target or not available(cat, src, deps):
                why = "formato di destinazione non compatibile" if not target else "dipendenza mancante"
                events.put(("status", i, "Saltato", why))
            else:
                events.put(("status", i, "In corso", ""))
                try:
                    folder = out / rel.parent
                    folder.mkdir(parents=True, exist_ok=True)
                    # i file parziali restano nella cartella temporanea, poi eliminata
                    with tempfile.TemporaryDirectory(dir=folder, ignore_cleanup_errors=True) as tmp:
                        part = Path(tmp) / f"{src.stem}.{target.lower()}"
                        if cat == "Immagini":
                            convert_image(src, part, o)
                        elif cat == "Documenti":
                            convert_document(src, part, deps, cancel)
                        else:
                            convert_media(src, part, o, deps["ffmpeg"], cancel)
                        if not part.exists() or not part.stat().st_size:
                            raise RuntimeError("il convertitore non ha prodotto alcun file")
                        final = unique_path(folder, src.stem, part.suffix)
                        part.replace(final)
                    events.put(("status", i, "Completato", str(final)))
                except Cancelled:
                    events.put(("status", i, "Saltato", "annullato"))
                    break
                except Exception as exc:
                    events.put(("status", i, "Errore", str(exc)))
        events.put(("progress", done, len(jobs)))
    events.put(("end", cancel.is_set()))


# ---------------- GUI ----------------
class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("ConvertiTutto")
        self.geometry("980x700")
        self.minsize(820, 560)
        self.deps, self.files, self.thread = detect(), [], None
        self.events, self.cancel = queue.Queue(), threading.Event()
        self.busy = False
        self.output = tk.StringVar()
        self.recursive = tk.BooleanVar()
        self.keep_exif = tk.BooleanVar(value=True)
        self.locked = []
        self.build()
        self.style_table()
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.after(100, self.poll)
        for error in BOOT_ERRORS:
            self.write(error)

    def button(self, parent, text, command, lock=True):
        b = ctk.CTkButton(parent, text=text, command=command, width=110)
        b.pack(side="left", padx=4, pady=4)
        if lock:
            self.locked.append(b)
        return b

    def row(self):
        frame = ctk.CTkFrame(self)
        frame.pack(fill="x", padx=10, pady=4)
        return frame

    def menu(self, parent, label, values, default):
        ctk.CTkLabel(parent, text=label).pack(side="left", padx=(8, 2))
        m = ctk.CTkOptionMenu(parent, values=values, width=110)
        m.set(default)
        m.pack(side="left", padx=4, pady=4)
        self.locked.append(m)
        return m

    def build(self):
        top = self.row()
        self.button(top, "Aggiungi file", self.pick_files)
        self.button(top, "Aggiungi cartella", self.pick_folder)
        sub = ctk.CTkCheckBox(top, text="Includi sottocartelle", variable=self.recursive)
        sub.pack(side="left", padx=8)
        self.button(top, "Svuota", self.clear)
        self.theme = ctk.CTkSwitch(top, text="Tema scuro", command=self.toggle_theme)
        self.theme.select()
        self.theme.pack(side="right", padx=8)
        ctk.CTkButton(top, text="Stato dipendenze", command=self.show_status).pack(side="right")

        out = self.row()
        ctk.CTkLabel(out, text="Destinazione").pack(side="left", padx=8)
        entry = ctk.CTkEntry(out, textvariable=self.output)
        entry.pack(side="left", fill="x", expand=True, padx=4, pady=4)
        self.locked.append(entry)
        self.button(out, "Sfoglia", self.pick_output)
        self.button(out, "Apri cartella destinazione", self.open_output, lock=False)

        opts = self.row()
        self.target = self.menu(opts, "Formato", ["Auto", "PNG", "JPG", "MP4", "MP3", "WAV", "PDF"], "Auto")
        self.size = self.menu(opts, "Dimensione", ["Originale", "Max 1920px", "Max 1080px"], "Originale")
        self.preset = self.menu(opts, "Video", list(VIDEO_PRESETS), "Bilanciata")
        self.bitrate = self.menu(opts, "Audio", ["128k", "192k", "320k"], "192k")

        img = self.row()
        self.quality_label = ctk.CTkLabel(img, text="Qualità JPG: 90%", width=130)
        self.quality_label.pack(side="left", padx=8)
        self.quality = ctk.CTkSlider(img, from_=70, to=100, number_of_steps=30,
                                     command=lambda v: self.quality_label.configure(
                                         text=f"Qualità JPG: {int(v)}%"))
        self.quality.set(90)
        self.quality.pack(side="left")
        exif = ctk.CTkCheckBox(img, text="Mantieni EXIF", variable=self.keep_exif)
        exif.pack(side="left", padx=20, pady=6)
        self.locked += [self.quality, exif, sub]

        table = self.row()
        table.pack_configure(fill="both", expand=True)
        self.tree = ttk.Treeview(table, columns=("file", "status"), show="headings", height=8)
        self.tree.heading("file", text="File")
        self.tree.heading("status", text="Stato")
        self.tree.column("file", width=700)
        self.tree.column("status", width=130, stretch=False)
        scroll = ctk.CTkScrollbar(table, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)

        bottom = self.row()
        self.button(bottom, "Converti", self.start)
        self.stop = self.button(bottom, "Annulla / Stop", self.cancel.set, lock=False)
        self.stop.configure(state="disabled")
        self.bar = ctk.CTkProgressBar(bottom)
        self.bar.set(0)
        self.bar.pack(side="left", fill="x", expand=True, padx=10)
        self.counter = ctk.CTkLabel(bottom, text="0 / 0", width=90)
        self.counter.pack(side="left")

        self.log = ctk.CTkTextbox(self, height=130, state="disabled")
        self.log.pack(fill="x", padx=10, pady=(4, 10))

    def style_table(self):
        dark = ctk.get_appearance_mode() == "Dark"
        bg, fg, head = ("#2b2b2b", "#eeeeee", "#1f1f1f") if dark else ("#ffffff", "#111111", "#dddddd")
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("Treeview", background=bg, fieldbackground=bg, foreground=fg, rowheight=26)
        style.configure("Treeview.Heading", background=head, foreground=fg)

    def toggle_theme(self):
        ctk.set_appearance_mode("dark" if self.theme.get() else "light")
        self.style_table()

    def write(self, text):
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def set_busy(self, busy):
        self.busy = busy
        for widget in self.locked:
            widget.configure(state="disabled" if busy else "normal")

    # --- selezione ---
    def default_output(self, path):
        if not self.output.get():
            self.output.set(str(path))

    def pick_files(self):
        names = filedialog.askopenfilenames(title="Scegli i file")
        if names:
            paths = [Path(n) for n in names]
            self.default_output(paths[0].parent / "convertiti")
            self.add([(p, Path(p.name)) for p in paths])

    def pick_folder(self):
        name = filedialog.askdirectory(title="Scegli la cartella")
        if not name:
            return
        root = Path(name).resolve()
        self.default_output(root.parent / f"{root.name}_convertiti" if root.name
                            else root / "convertiti")
        out = Path(self.output.get()).resolve()
        recursive = self.recursive.get()
        self.set_busy(True)
        self.write(f"Scansione di {root}...")

        def scan():
            found = []
            for folder, dirs, names in os.walk(root):
                here = Path(folder)
                # esclude la destinazione per evitare di riconvertire i risultati
                dirs[:] = [d for d in dirs if recursive and (here / d) != out]
                found += [(here / n, (here / n).relative_to(root)) for n in sorted(names)]
            self.events.put(("scanned", found))

        threading.Thread(target=scan, daemon=True).start()

    def add(self, items):
        known = {p for p, _ in self.files}
        for path, rel in items:
            if path not in known:
                self.tree.insert("", "end", iid=str(len(self.files)), values=(str(path), "In attesa"))
                self.files.append((path, rel))
        self.counter.configure(text=f"0 / {len(self.files)}")

    def clear(self):
        self.files.clear()
        self.tree.delete(*self.tree.get_children())
        self.output.set("")
        self.bar.set(0)
        self.counter.configure(text="0 / 0")

    def pick_output(self):
        name = filedialog.askdirectory(title="Cartella di destinazione")
        if name:
            self.output.set(name)

    def open_output(self):
        path = self.output.get()
        if not path or not os.path.isdir(path):
            return messagebox.showinfo("ConvertiTutto", "La cartella non esiste ancora.")
        try:
            if WIN:
                os.startfile(path)
            else:
                subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", path])
        except OSError as exc:
            self.write(f"Impossibile aprire la cartella: {exc}")

    # --- conversione ---
    def start(self):
        if not self.files or not self.output.get().strip():
            return messagebox.showwarning("ConvertiTutto", "Scegli i file e la destinazione.")
        out = Path(self.output.get()).expanduser().resolve()
        try:
            out.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            return messagebox.showerror("ConvertiTutto", f"Destinazione non utilizzabile:\n{exc}")
        options = {"target": self.target.get(), "quality": int(self.quality.get()),
                   "size": {"Max 1920px": 1920, "Max 1080px": 1080}.get(self.size.get()),
                   "exif": self.keep_exif.get(), "preset": self.preset.get(),
                   "bitrate": self.bitrate.get()}
        jobs = [(i, p.resolve(), rel) for i, (p, rel) in enumerate(self.files)]
        for i, *_ in jobs:
            self.tree.set(str(i), "status", "In attesa")
        self.cancel.clear()
        self.bar.set(0)
        self.counter.configure(text=f"0 / {len(jobs)}")
        self.set_busy(True)
        self.stop.configure(state="normal")
        self.thread = threading.Thread(target=worker, daemon=True, args=(
            jobs, out, options, dict(self.deps), self.cancel, self.events))
        self.thread.start()

    def poll(self):
        """Unico punto in cui i messaggi dei thread aggiornano la GUI."""
        while not self.events.empty():
            kind, *data = self.events.get()
            if kind == "status":
                i, state, detail = data
                self.tree.set(str(i), "status", state)
                self.tree.see(str(i))
                self.write(f"{self.files[i][0].name}: {state} {detail}")
            elif kind == "progress":
                self.bar.set(data[0] / data[1])
                self.counter.configure(text=f"{data[0]} / {data[1]}")
            elif kind == "scanned":
                self.set_busy(False)
                self.add(data[0])
                self.write(f"Trovati {len(data[0])} file.")
            elif kind == "installed":
                BOOT_ERRORS[:] = data[0]
                self.deps = detect()
                self.set_busy(False)
                self.show_status()
            elif kind == "end":
                self.set_busy(False)
                self.stop.configure(state="disabled")
                self.write("Conversione annullata." if data[0] else "Conversione terminata.")
        self.after(100, self.poll)

    def show_status(self):
        old = getattr(self, "status_window", None)
        if old and old.winfo_exists():
            old.destroy()
        win = self.status_window = ctk.CTkToplevel(self)
        win.title("Stato dipendenze")
        win.geometry("620x440")
        box = ctk.CTkTextbox(win, wrap="word")
        box.pack(fill="both", expand=True, padx=10, pady=10)
        box.insert("end", status_report(self.deps))
        box.configure(state="disabled")

        def retry():
            self.deps = detect()
            self.show_status()

        def install():
            if self.busy:
                return
            self.set_busy(True)
            self.write("Installazione dei pacchetti mancanti...")
            win.destroy()
            threading.Thread(target=lambda: self.events.put(("installed", install_missing())),
                             daemon=True).start()

        ctk.CTkButton(win, text="Riprova rilevamento", command=retry).pack(side="left", padx=10, pady=10)
        if not FROZEN:
            ctk.CTkButton(win, text="Installa mancanti", command=install).pack(side="left", pady=10)
        win.after(200, win.lift)

    def close(self):
        if self.thread and self.thread.is_alive():
            if not messagebox.askyesno("ConvertiTutto", "Interrompere la conversione e uscire?"):
                return
            self.cancel.set()
            self.thread.join(timeout=10)
        self.destroy()


if __name__ == "__main__":
    ctk.set_appearance_mode("dark")
    App().mainloop()
