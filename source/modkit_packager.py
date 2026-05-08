import sys
import tkinter as tk
from tkinter import ttk, filedialog, scrolledtext, messagebox
import subprocess
import threading
import json
import os

APP_VERSION = "1.0.0"

if sys.platform == "win32":
    try:
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            windll.user32.SetProcessDPIAware()
        except Exception:
            pass

try:
    import sv_ttk
    _HAS_SV_TTK = True
except ImportError:
    _HAS_SV_TTK = False

# Settings are stored in %APPDATA%\inZOI ModKit Packager\settings.json
_APPDATA_DIR  = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")),
                             "inZOI ModKit Packager")
SETTINGS_FILE = os.path.join(_APPDATA_DIR, "settings.json")

DEFAULTS = {
    "modkit_root":  "",
    "project_file": "",
    "archive_dir":  "",
    "platform":     "Win64",
    "skip_build":   True,
    "pak":          True,
    "iostore":      True,
    "compressed":   True,
    "stage":        True,
    "archive_flag": True,
    "package":      True,
    "prereqs":      True,
    "manifests":    True,
}

OPTIONS = [
    ("skip_build",   "Skip Build",   "Skip UBT build step — required for stripped ModKit"),
    ("pak",          "Pak",          "Create .pak file"),
    ("iostore",      "IoStore",      "Create IoStore containers (.utoc / .ucas)"),
    ("compressed",   "Compressed",   "Compress packaged output"),
    ("stage",        "Stage",        "Stage output files"),
    ("archive_flag", "Archive",      "Archive the staged output"),
    ("package",      "Package",      "Run the package step"),
    ("prereqs",      "Prereqs",      "Include prerequisite installers"),
    ("manifests",    "Manifests",    "Generate file manifests"),
]

_TOOLTIP_BG = "#3a3a3a" if _HAS_SV_TTK else "#ffffe0"
_TOOLTIP_FG = "#d4d4d4" if _HAS_SV_TTK else "#000000"


class Tooltip:
    def __init__(self, widget, text):
        self.tip = None
        widget.bind("<Enter>", lambda _: self._show(widget, text))
        widget.bind("<Leave>", lambda _: self._hide())

    def _show(self, widget, text):
        x = widget.winfo_rootx() + 20
        y = widget.winfo_rooty() + widget.winfo_height() + 4
        self.tip = tk.Toplevel(widget)
        self.tip.wm_overrideredirect(True)
        self.tip.wm_geometry(f"+{x}+{y}")
        ttk.Label(self.tip, text=text, background=_TOOLTIP_BG, foreground=_TOOLTIP_FG,
                  relief="solid", borderwidth=1, padding=(6, 3)).pack()

    def _hide(self):
        if self.tip:
            self.tip.destroy()
            self.tip = None


class ModKitPackager:
    def __init__(self, root):
        self.root = root
        self.root.title("inZOI ModKit Packager")
        self.root.geometry("920x760")
        self.root.minsize(700, 580)
        self.root.resizable(True, True)
        self.process = None
        if _HAS_SV_TTK:
            sv_ttk.set_theme("dark")
        self.settings = self._load_settings()
        self._build_ui()
        self._refresh_preview()
        self._apply_dark_titlebar()

    # ── Window chrome ──────────────────────────────────────────────────────────

    def _apply_dark_titlebar(self):
        try:
            from ctypes import windll, byref, sizeof, c_int
            self.root.update()
            hwnd = windll.user32.GetParent(self.root.winfo_id())
            if not hwnd:
                hwnd = self.root.winfo_id()
            value = c_int(1)
            windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, byref(value), sizeof(value))
        except Exception:
            pass

    # ── Settings ───────────────────────────────────────────────────────────────

    def _load_settings(self):
        settings = DEFAULTS.copy()
        try:
            if os.path.exists(SETTINGS_FILE):
                with open(SETTINGS_FILE, encoding="utf-8") as f:
                    saved = json.load(f)
                for k, default in DEFAULTS.items():
                    if k in saved:
                        v = saved[k]
                        settings[k] = bool(v) if isinstance(default, bool) else v
        except Exception:
            pass
        return settings

    def _save_settings(self):
        self._sync_settings()
        try:
            os.makedirs(_APPDATA_DIR, exist_ok=True)
            with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
                json.dump(self.settings, f, indent=2)
            self._set_status("Settings saved.", "#4ec9b0")
            self._log("Settings saved.", "success")
            self._update_settings_display()
        except Exception as e:
            messagebox.showerror("Error", f"Could not save settings:\n{e}")

    def _clear_settings(self):
        if not messagebox.askyesno("Clear Settings",
                "This will erase all saved settings and reset the form to defaults.\n\nContinue?"):
            return
        try:
            if os.path.exists(SETTINGS_FILE):
                os.remove(SETTINGS_FILE)
        except Exception as e:
            messagebox.showerror("Error", f"Could not clear settings:\n{e}")
            return
        self.settings = DEFAULTS.copy()
        self.v_modkit.set("")
        self.v_project.set("")
        self.v_archive.set("")
        self.v_platform.set("Win64")
        for key, var in self.option_vars.items():
            var.set(DEFAULTS.get(key, False))
        self._refresh_preview()
        self._update_settings_display()
        self._set_status("Settings cleared.", "#4ec9b0")
        self._log("Settings cleared and reset to defaults.", "success")

    def _sync_settings(self):
        self.settings["modkit_root"]  = self.v_modkit.get()
        self.settings["project_file"] = self.v_project.get()
        self.settings["archive_dir"]  = self.v_archive.get()
        self.settings["platform"]     = self.v_platform.get()
        for key, var in self.option_vars.items():
            self.settings[key] = var.get()

    def _update_settings_display(self):
        """Refresh the read-only path entries on the Settings tab."""
        for key, var in self._settings_display_vars.items():
            var.set(self.settings.get(key, ""))

    # ── UI construction ────────────────────────────────────────────────────────

    def _build_ui(self):
        # Status bar — packed first so it pins to the bottom
        ttk.Separator(self.root, orient=tk.HORIZONTAL).pack(side=tk.BOTTOM, fill=tk.X)
        sb = ttk.Frame(self.root, padding=(8, 3))
        sb.pack(side=tk.BOTTOM, fill=tk.X)
        self._status_var = tk.StringVar(value="Ready.")
        self._status_lbl = ttk.Label(sb, textvariable=self._status_var, foreground="#888888")
        self._status_lbl.pack(side=tk.LEFT)

        outer = ttk.Frame(self.root, padding=12)
        outer.pack(fill=tk.BOTH, expand=True)
        self.notebook = ttk.Notebook(outer)
        self.notebook.pack(fill=tk.BOTH, expand=True)

        packer_tab   = ttk.Frame(self.notebook, padding=8)
        settings_tab = ttk.Frame(self.notebook, padding=8)
        about_tab    = ttk.Frame(self.notebook, padding=8)
        self.notebook.add(packer_tab,   text="  Packer  ")
        self.notebook.add(settings_tab, text="  Settings  ")
        self.notebook.add(about_tab,    text="  About  ")

        self._build_packer_tab(packer_tab)
        self._build_settings_tab(settings_tab)
        self._build_about_tab(about_tab)

    def _build_packer_tab(self, parent):
        # Paths
        pf = ttk.LabelFrame(parent, text="Paths", padding=8)
        pf.pack(fill=tk.X, pady=(0, 6))
        pf.columnconfigure(1, weight=1)
        self.v_modkit  = self._path_row(pf, "ModKit Root:",   0, self.settings["modkit_root"],  folder=True)
        self.v_project = self._path_row(pf, "Uproject File:", 1, self.settings["project_file"], folder=False)
        self.v_archive = self._path_row(pf, "Output Folder:", 2, self.settings["archive_dir"],  folder=True)
        ttk.Label(pf, text="Platform:").grid(row=3, column=0, sticky=tk.W, padx=(0, 8), pady=4)
        self.v_platform = tk.StringVar(value=self.settings["platform"])
        self.v_platform.trace_add("write", lambda *_: self._refresh_preview())
        ttk.Combobox(pf, textvariable=self.v_platform, values=["Win64"],
                     state="disabled", width=10).grid(row=3, column=1, sticky=tk.W, pady=4)

        # Options
        of = ttk.LabelFrame(parent, text="Options", padding=8)
        of.pack(fill=tk.X, pady=(0, 6))
        REQUIRED = {"skip_build", "pak", "iostore", "stage", "package"}
        self.option_vars = {}
        for i, (key, label, tip) in enumerate(OPTIONS):
            var = tk.BooleanVar(value=self.settings.get(key, False))
            var.trace_add("write", lambda *_: self._refresh_preview())
            self.option_vars[key] = var
            cb = ttk.Checkbutton(of, text=label, variable=var)
            cb.grid(row=i // 5, column=i % 5, sticky=tk.W, padx=8, pady=3)
            if key in REQUIRED:
                var.set(True)
                cb.config(state=tk.DISABLED)
            Tooltip(cb, tip)

        # Command preview
        pvf = ttk.LabelFrame(parent, text="Command Preview", padding=8)
        pvf.pack(fill=tk.X, pady=(0, 6))
        self.preview = tk.Text(pvf, height=3, wrap=tk.WORD, state=tk.DISABLED,
                               bg="#252526", fg="#cccccc", font=("Consolas", 9),
                               relief="flat", insertbackground="#cccccc")
        self.preview.pack(fill=tk.X)

        # Buttons
        bf = ttk.Frame(parent)
        bf.pack(fill=tk.X, pady=(0, 6))
        ttk.Button(bf, text="Cook Only",      command=self._run_cook).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(bf, text="Package Only",   command=self._run_package).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(bf, text="Cook + Package", command=self._run_both).pack(side=tk.LEFT, padx=(0, 4))
        self.stop_btn = ttk.Button(bf, text="Stop", command=self._stop, state=tk.DISABLED)
        self.stop_btn.pack(side=tk.LEFT, padx=(0, 16))
        ttk.Button(bf, text="Clear Log",     command=self._clear_log).pack(side=tk.RIGHT)
        ttk.Button(bf, text="Save Settings", command=self._save_settings).pack(side=tk.RIGHT, padx=(0, 4))

        # Log
        lf = ttk.LabelFrame(parent, text="Output", padding=8)
        lf.pack(fill=tk.BOTH, expand=True)
        self.log_widget = scrolledtext.ScrolledText(
            lf, wrap=tk.WORD, state=tk.DISABLED,
            font=("Consolas", 9), bg="#1e1e1e", fg="#d4d4d4")
        self.log_widget.pack(fill=tk.BOTH, expand=True)
        self.log_widget.tag_config("error",   foreground="#f44747")
        self.log_widget.tag_config("warning", foreground="#dcdcaa")
        self.log_widget.tag_config("success", foreground="#4ec9b0")
        self.log_widget.tag_config("info",    foreground="#9cdcfe")

    def _build_settings_tab(self, parent):
        # Saved-values display
        sf = ttk.LabelFrame(parent, text="Saved Settings", padding=12)
        sf.pack(fill=tk.X, pady=(0, 12))
        sf.columnconfigure(1, weight=1)
        display_keys = [
            ("ModKit Root",   "modkit_root"),
            ("Uproject File", "project_file"),
            ("Output Folder", "archive_dir"),
            ("Platform",      "platform"),
        ]
        self._settings_display_vars = {}
        for row, (lbl, key) in enumerate(display_keys):
            ttk.Label(sf, text=f"{lbl}:", foreground="#888888").grid(
                row=row, column=0, sticky=tk.W, padx=(0, 12), pady=3)
            var = tk.StringVar(value=self.settings.get(key, ""))
            self._settings_display_vars[key] = var
            ttk.Entry(sf, textvariable=var, state="readonly").grid(
                row=row, column=1, sticky=tk.EW, pady=3)
        ttk.Label(sf,
                  text=(f"Settings are stored in:\n{SETTINGS_FILE}"),
                  foreground="#555555", font=("Segoe UI", 8)).grid(
            row=len(display_keys), column=0, columnspan=2, sticky=tk.W, pady=(10, 2))

        # Actions
        af = ttk.LabelFrame(parent, text="Actions", padding=12)
        af.pack(fill=tk.X)
        ttk.Label(af, text="Reset all saved settings and clear the form back to defaults.",
                  foreground="#888888").pack(anchor=tk.W, pady=(0, 8))
        ttk.Button(af, text="Clear Saved Settings", command=self._clear_settings).pack(anchor=tk.W)

    # ── About tab ──────────────────────────────────────────────────────────────

    def _build_about_tab(self, parent):
        # App identity
        hf = ttk.Frame(parent, padding=(0, 8, 0, 16))
        hf.pack(fill=tk.X)
        ttk.Label(hf, text="inZOI ModKit Packager",
                  font=("Segoe UI", 16, "bold")).pack(anchor=tk.CENTER)
        ttk.Label(hf, text=f"Version {APP_VERSION}",
                  font=("Segoe UI", 10), foreground="#888888").pack(anchor=tk.CENTER, pady=(4, 0))
        ttk.Label(hf, text=(
            "A GUI wrapper around Unreal Engine's Automation Tool (RunUAT)\n"
            "for cooking and packaging inZOI mods with the stripped inZOI ModKit (UE 5.6.1)."
        ), justify=tk.CENTER, foreground="#aaaaaa").pack(anchor=tk.CENTER, pady=(8, 0))
        ttk.Label(hf, text="Built with Python 3  ·  tkinter  ·  sv_ttk",
                  foreground="#555555", font=("Segoe UI", 8)).pack(anchor=tk.CENTER, pady=(6, 0))

        ttk.Separator(parent, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=(0, 12))

        # How to Use
        ttk.Label(parent, text="How to Use",
                  font=("Segoe UI", 11, "bold")).pack(anchor=tk.W, pady=(0, 6))
        guide_frame = ttk.Frame(parent)
        guide_frame.pack(fill=tk.BOTH, expand=True)
        text = scrolledtext.ScrolledText(
            guide_frame, wrap=tk.WORD, font=("Segoe UI", 9),
            bg="#1e1e1e", fg="#d4d4d4", relief="flat")
        text.pack(fill=tk.BOTH, expand=True)
        guide = (
            "1.  Set ModKit Root\n"
            "    Point this to the top-level inZOI ModKit folder — the one\n"
            "    that contains an Engine\\ subfolder.\n\n"
            "2.  Set Uproject File\n"
            "    Browse to your mod project's .uproject file.\n\n"
            "3.  Set Output Folder\n"
            "    Choose where the packaged mod files will be written.\n\n"
            "4.  Configure Options\n"
            "    The required options (Skip Build, Pak, IoStore, Stage, Package)\n"
            "    are locked on — the stripped ModKit needs them. Toggle Compressed,\n"
            "    Archive, Prereqs, and Manifests as needed for your workflow.\n\n"
            "5.  Pick an action\n"
            "    Cook Only      — processes assets, no output files yet.\n"
            "    Package Only   — packages already-cooked content.\n"
            "    Cook + Package — full end-to-end build (recommended).\n\n"
            "6.  Watch the Output log\n"
            "    Lines are colour-coded: cyan = info, yellow = warning,\n"
            "    red = error, teal = success.\n"
            "    A final exit code of 0 means the build succeeded.\n\n"
            "7.  Save your paths\n"
            "    Click Save Settings so your paths are remembered next time.\n"
            "    To reset everything, go to the Settings tab and click\n"
            "    Clear Saved Settings."
        )
        text.insert("1.0", guide)
        text.config(state=tk.DISABLED)

    def _path_row(self, parent, label, row, initial, folder):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky=tk.W, padx=(0, 8), pady=4)
        var = tk.StringVar(value=initial)
        var.trace_add("write", lambda *_: self._refresh_preview())
        ttk.Entry(parent, textvariable=var).grid(row=row, column=1, sticky=tk.EW, pady=4)
        cmd = (lambda v=var: self._browse_folder(v)) if folder else (lambda v=var: self._browse_file(v))
        ttk.Button(parent, text="Browse", command=cmd).grid(row=row, column=2, padx=(4, 0), pady=4)
        return var

    # ── File dialogs ───────────────────────────────────────────────────────────

    def _browse_folder(self, var):
        start = var.get() if os.path.isdir(var.get()) else os.path.expanduser("~")
        path = filedialog.askdirectory(initialdir=start)
        if path:
            var.set(os.path.normpath(path))

    def _browse_file(self, var):
        start = os.path.dirname(var.get()) if var.get() else os.path.expanduser("~")
        path = filedialog.askopenfilename(
            initialdir=start,
            filetypes=[("UProject Files", "*.uproject"), ("All Files", "*.*")])
        if path:
            var.set(os.path.normpath(path))

    # ── Derived paths ──────────────────────────────────────────────────────────

    def _uat_path(self):
        return os.path.join(self.v_modkit.get(), "Engine", "Build", "BatchFiles", "RunUAT.bat")

    def _exe_path(self):
        return os.path.join(self.v_modkit.get(), "Engine", "Binaries", "Win64", "UnrealEditor-Cmd.exe")

    def _target_receipt_path(self):
        return os.path.join(self.v_modkit.get(), "Engine", "Binaries", "Win64", "UnrealGame.target")

    # ── Command building ───────────────────────────────────────────────────────

    def _build_cmd(self, mode):
        """
        mode "cook"    — cook only, no packaging
        mode "package" — skip cook, package existing cooked content
        mode "both"    — cook then package
        """
        o        = {k: v.get() for k, v in self.option_vars.items()}
        project  = self.v_project.get()
        archive  = self.v_archive.get()
        platform = self.v_platform.get()
        cmd = [
            self._uat_path(), "BuildCookRun",
            "-nop4", "-utf8output", "-nocompileeditor", "-skipbuildeditor",
            f"-project={project}", f"-unrealexe={self._exe_path()}",
            f"-platform={platform}", "-installed",
        ]
        if mode in ("cook", "both"):
            cmd.append("-cook")
        else:
            cmd.append("-skipcook")
        # Always skip build for cook-only and package-only (stripped engine);
        # for "both" respect the checkbox so users with a full engine can opt in.
        if mode in ("cook", "package") or o["skip_build"]:
            cmd.append("-skipbuild")
        if mode in ("package", "both"):
            flag_map = {
                "stage": "stage", "archive_flag": "archive", "package": "package",
                "pak": "pak", "iostore": "iostore", "compressed": "compressed",
                "prereqs": "prereqs", "manifests": "manifests",
            }
            for key, cli in flag_map.items():
                if o[key]:
                    cmd.append(f"-{cli}")
            if archive:
                cmd.append(f"-archivedirectory={archive}")
        cmd += ["-nocompile", "-nocompileuat"]
        return cmd

    # ── Preview ────────────────────────────────────────────────────────────────

    def _refresh_preview(self, *_):
        try:
            cmd  = self._build_cmd("package")
            text = " ".join(f'"{c}"' if " " in c else c for c in cmd)
            self.preview.config(state=tk.NORMAL)
            self.preview.delete("1.0", tk.END)
            self.preview.insert("1.0", text)
            self.preview.config(state=tk.DISABLED)
        except Exception:
            pass

    # ── Status ─────────────────────────────────────────────────────────────────

    def _set_status(self, text, color="#888888"):
        self._status_var.set(text)
        self._status_lbl.configure(foreground=color)

    # ── Logging ────────────────────────────────────────────────────────────────

    def _log(self, text, tag=None):
        self.log_widget.config(state=tk.NORMAL)
        self.log_widget.insert(tk.END, text + "\n", tag or "")
        self.log_widget.see(tk.END)
        self.log_widget.config(state=tk.DISABLED)

    def _clear_log(self):
        self.log_widget.config(state=tk.NORMAL)
        self.log_widget.delete("1.0", tk.END)
        self.log_widget.config(state=tk.DISABLED)

    # ── Validation ─────────────────────────────────────────────────────────────

    def _validate(self):
        if not self.v_modkit.get():
            messagebox.showerror("Missing Path", "ModKit root path is required.")
            return False
        if not self.v_project.get():
            messagebox.showerror("Missing Path", "Project file path is required.")
            return False
        if not os.path.exists(self._uat_path()):
            messagebox.showerror("Not Found",
                f"RunUAT.bat not found at:\n{self._uat_path()}\n\nCheck your ModKit root path.")
            return False
        return True

    # ── Run ────────────────────────────────────────────────────────────────────

    def _run_cook(self):
        if self._validate(): self._execute(self._build_cmd("cook"))

    def _run_package(self):
        if self._validate(): self._execute(self._build_cmd("package"))

    def _run_both(self):
        if self._validate(): self._execute(self._build_cmd("both"))

    def _stop(self):
        if self.process:
            self.process.terminate()
            self._log("Process terminated by user.", "warning")

    def _ensure_target_receipt(self):
        path = self._target_receipt_path()
        receipt = (
            '{\n\t"TargetName": "UnrealGame",\n\t"Platform": "Win64",\n'
            '\t"Configuration": "Development",\n\t"TargetType": "Game",\n'
            '\t"IsTestTarget": false,\n\t"Architecture": "x64",\n'
            '\t"Launch": "$(EngineDir)/Binaries/Win64/UnrealEditor-Cmd.exe",\n'
            '\t"Version":\n\t{\n'
            '\t\t"MajorVersion": 5,\n\t\t"MinorVersion": 6,\n\t\t"PatchVersion": 1,\n'
            '\t\t"Changelist": 0,\n\t\t"CompatibleChangelist": 43139311,\n'
            '\t\t"IsLicenseeVersion": 0,\n\t\t"IsPromotedBuild": 0,\n'
            '\t\t"BranchName": "UE5",\n'
            '\t\t"BuildId": "00000000-0000-0000-0000-000000000000"\n\t},\n'
            '\t"BuildProducts": [],\n\t"RuntimeDependencies": [],\n'
            '\t"AdditionalProperties": []\n}\n'
        )
        if not os.path.exists(path):
            try:
                with open(path, "w") as f:
                    f.write(receipt)
                self._log(f"Created UnrealGame.target stub at:\n  {path}", "info")
            except Exception as e:
                self._log(f"Warning: could not write UnrealGame.target: {e}", "warning")

    def _execute(self, cmd):
        self._clear_log()
        self._sync_settings()
        self._ensure_target_receipt()
        self._set_status("Running…", "#dcdcaa")
        display = " ".join(f'"{c}"' if " " in c else c for c in cmd)
        self._log(f"Running: {display}", "info")
        self._log("─" * 70, "info")

        def run():
            self.root.after(0, lambda: self.stop_btn.config(state=tk.NORMAL))
            try:
                self.process = subprocess.Popen(
                    cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, encoding='utf-8', errors='replace',
                    bufsize=1, creationflags=subprocess.CREATE_NO_WINDOW)
                for raw in self.process.stdout:
                    line = raw.rstrip()
                    if not line:
                        continue
                    low = line.lower()
                    _benign = ("failed finding perfect hashmap",)
                    tag = ("success" if any(w in low for w in ("success", "completed", "done")) else
                           "warning" if ("warning" in low or any(w in low for w in _benign)) else
                           "error"   if any(w in low for w in ("error", "failed", "exception")) else
                           None)
                    self.root.after(0, self._log, line, tag)
                self.process.wait()
                rc    = self.process.returncode
                color = "#4ec9b0" if rc == 0 else "#f44747"
                self.root.after(0, self._log, f"\nFinished — exit code {rc}",
                                "success" if rc == 0 else "error")
                self.root.after(0, lambda c=color, r=rc: self._set_status(f"Done — exit code {r}.", c))
            except Exception as e:
                self.root.after(0, self._log, f"Failed to launch process: {e}", "error")
                self.root.after(0, lambda: self._set_status("Error launching process.", "#f44747"))
            finally:
                self.root.after(0, lambda: self.stop_btn.config(state=tk.DISABLED))
                self.process = None

        threading.Thread(target=run, daemon=True).start()


if __name__ == "__main__":
    root = tk.Tk()
    ModKitPackager(root)
    root.mainloop()
