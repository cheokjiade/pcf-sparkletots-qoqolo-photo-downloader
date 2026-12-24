import os
import sys
import threading
import traceback
import webbrowser
from datetime import datetime
from pathlib import Path
from tkinter import filedialog

import customtkinter as ctk

# Import downloader functions - support both package install and direct run
try:
    from qoqolodownloader.downloader import (
        load_config, save_config, create_driver, find_chrome, run_downloads,
    )
except ImportError:
    from downloader import (
        load_config, save_config, create_driver, find_chrome, run_downloads,
    )

# Resolve paths for both development and PyInstaller bundled mode
if getattr(sys, 'frozen', False):
    SCRIPT_DIR = Path(sys.executable).parent
else:
    SCRIPT_DIR = Path(__file__).parent


MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
LOGIN_URL = "https://pcfsparkletots.qoqolo.com/"
CHROME_URL = "https://www.google.com/chrome/"


def find_config_path():
    """Find config.properties in script dir or CWD."""
    candidates = [
        SCRIPT_DIR / "config.properties",
        Path.cwd() / "config.properties",
    ]
    for p in candidates:
        if p.exists():
            return str(p)
    return str(candidates[0])  # default to script dir even if not found


class QoqoloDownloaderApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("Qoqolo Downloader")
        self.geometry("720x750")
        self.minsize(600, 600)

        self.cancel_event = threading.Event()
        self.download_thread = None
        self.config_path = find_config_path()
        self.advanced_visible = False

        # Store widget references
        self.entries = {}
        self.check_vars = {}
        self.month_vars = []

        self._build_ui()
        self._load_config()

    def _build_ui(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # Main scrollable frame
        self.main_frame = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.main_frame.grid(row=0, column=0, sticky="nsew", padx=10, pady=(10, 0))
        self.main_frame.grid_columnconfigure(0, weight=1)

        row = 0
        row = self._build_requirements_section(self.main_frame, row)
        row = self._build_credentials_section(self.main_frame, row)
        row = self._build_child_section(self.main_frame, row)
        row = self._build_download_options_section(self.main_frame, row)
        row = self._build_output_section(self.main_frame, row)
        row = self._build_advanced_section(self.main_frame, row)
        row = self._build_action_buttons(self.main_frame, row)
        row = self._build_progress_section(self.main_frame, row)
        row = self._build_log_section(self.main_frame, row)

    # ── Section builders ─────────────────────────────────

    def _build_requirements_section(self, parent, row):
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.grid(row=row, column=0, sticky="ew", pady=(5, 2))
        frame.grid_columnconfigure(0, weight=1)
        self.chrome_label = ctk.CTkLabel(frame, text="", justify="left", wraplength=430)
        self.chrome_label.grid(row=0, column=0, sticky="w")
        self.chrome_buttons = ctk.CTkFrame(frame, fg_color="transparent")
        self.chrome_buttons.grid(row=0, column=1)
        ctk.CTkButton(self.chrome_buttons, text="Get Chrome", width=90,
                      command=lambda: webbrowser.open(CHROME_URL)).grid(row=0, column=0, padx=(5, 0))
        ctk.CTkButton(self.chrome_buttons, text="Check again", width=90,
                      command=self._check_chrome).grid(row=0, column=1, padx=(5, 0))
        self._check_chrome()
        return row + 1

    def _build_credentials_section(self, parent, row):
        label = ctk.CTkLabel(parent, text="Credentials", font=ctk.CTkFont(size=14, weight="bold"))
        label.grid(row=row, column=0, sticky="w", pady=(5, 2))
        row += 1

        cred_frame = ctk.CTkFrame(parent, fg_color="transparent")
        cred_frame.grid(row=row, column=0, sticky="ew", pady=(0, 5))
        cred_frame.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(cred_frame, text="Username:").grid(row=0, column=0, sticky="w", padx=(0, 10), pady=2)
        self.entries["username"] = ctk.CTkEntry(cred_frame, placeholder_text="your@email.com")
        self.entries["username"].grid(row=0, column=1, sticky="ew", pady=2)

        ctk.CTkLabel(cred_frame, text="Password:").grid(row=1, column=0, sticky="w", padx=(0, 10), pady=2)
        pw_frame = ctk.CTkFrame(cred_frame, fg_color="transparent")
        pw_frame.grid(row=1, column=1, sticky="ew", pady=2)
        pw_frame.grid_columnconfigure(0, weight=1)

        self.entries["password"] = ctk.CTkEntry(pw_frame, show="*", placeholder_text="password")
        self.entries["password"].grid(row=0, column=0, sticky="ew")
        self.show_pw_btn = ctk.CTkButton(pw_frame, text="Show", width=50, command=self._toggle_password)
        self.show_pw_btn.grid(row=0, column=1, padx=(5, 0))

        ctk.CTkLabel(cred_frame, text="Use your PCF Sparkletots parent portal login:",
                     font=ctk.CTkFont(size=11), text_color="gray").grid(row=2, column=0, columnspan=2, sticky="w")
        self.login_link = ctk.CTkButton(
            cred_frame, text=LOGIN_URL, anchor="w", height=20, fg_color="transparent",
            hover_color=("gray80", "gray30"), text_color=("#1a5fb4", "#78aeed"),
            font=ctk.CTkFont(size=12, underline=True),
            command=lambda: webbrowser.open(self.entries["page_login"].get()))
        self.login_link.grid(row=3, column=0, columnspan=2, sticky="w")

        row += 1
        return row

    def _build_child_section(self, parent, row):
        label = ctk.CTkLabel(parent, text="Child", font=ctk.CTkFont(size=14, weight="bold"))
        label.grid(row=row, column=0, sticky="w", pady=(10, 2))
        row += 1

        child_frame = ctk.CTkFrame(parent, fg_color="transparent")
        child_frame.grid(row=row, column=0, sticky="ew", pady=(0, 5))
        child_frame.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(child_frame, text="Child Name:").grid(row=0, column=0, sticky="w", padx=(0, 10), pady=2)
        self.entries["childname"] = ctk.CTkEntry(child_frame, placeholder_text="Child Name")
        self.entries["childname"].grid(row=0, column=1, sticky="ew", pady=2)

        hint = ctk.CTkLabel(child_frame, text="Full name as shown on the portal. For more than one child, separate the names with commas.",
                            font=ctk.CTkFont(size=11), text_color="gray")
        hint.grid(row=1, column=0, columnspan=2, sticky="w", pady=(0, 2))

        row += 1
        return row

    def _build_download_options_section(self, parent, row):
        label = ctk.CTkLabel(parent, text="Download Options", font=ctk.CTkFont(size=14, weight="bold"))
        label.grid(row=row, column=0, sticky="w", pady=(10, 2))
        row += 1

        opts_frame = ctk.CTkFrame(parent, fg_color="transparent")
        opts_frame.grid(row=row, column=0, sticky="ew", pady=(0, 5))
        opts_frame.grid_columnconfigure((0, 1, 2), weight=1)

        # Checkboxes
        self.check_vars["download_checkin"] = ctk.StringVar(value="yes")
        cb1 = ctk.CTkCheckBox(opts_frame, text="Check-in/out photos",
                              variable=self.check_vars["download_checkin"],
                              onvalue="yes", offvalue="no")
        cb1.grid(row=0, column=0, sticky="w", pady=2)

        self.check_vars["download_activities"] = ctk.StringVar(value="yes")
        cb2 = ctk.CTkCheckBox(opts_frame, text="Class photos and videos",
                              variable=self.check_vars["download_activities"],
                              onvalue="yes", offvalue="no")
        cb2.grid(row=0, column=1, sticky="w", pady=2)

        self.check_vars["download_attachments"] = ctk.StringVar(value="yes")
        cb3 = ctk.CTkCheckBox(opts_frame, text="Announcement files",
                              variable=self.check_vars["download_attachments"],
                              onvalue="yes", offvalue="no")
        cb3.grid(row=0, column=2, sticky="w", pady=2)
        ctk.CTkLabel(opts_frame, text="Downloading announcement files marks those announcements as read on the portal.",
                     font=ctk.CTkFont(size=11), text_color="gray").grid(row=1, column=0, columnspan=3, sticky="w")

        # Months and Year
        fields_frame = ctk.CTkFrame(parent, fg_color="transparent")
        fields_frame.grid(row=row + 1, column=0, sticky="ew", pady=(0, 5))
        fields_frame.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(fields_frame, text="Check-in/out\nmonths:", justify="left").grid(
            row=0, column=0, sticky="nw", padx=(0, 10), pady=2)
        months_frame = ctk.CTkFrame(fields_frame, fg_color="transparent")
        months_frame.grid(row=0, column=1, sticky="ew", pady=2)
        for i, name in enumerate(MONTHS):
            var = ctk.BooleanVar(value=True)
            self.month_vars.append(var)
            ctk.CTkCheckBox(months_frame, text=name, variable=var, width=75).grid(
                row=i // 6, column=i % 6, sticky="w", pady=2)
        for i, (text, value) in enumerate((("All", True), ("None", False))):
            ctk.CTkButton(months_frame, text=text, width=50,
                          command=lambda v=value: self._set_months(range(1, 13) if v else ())).grid(
                row=i, column=6, padx=(5, 0), pady=2)

        ctk.CTkLabel(fields_frame, text="Year:").grid(row=1, column=0, sticky="w", padx=(0, 10), pady=2)
        self.entries["signin_year_to_download"] = ctk.CTkEntry(fields_frame)
        self.entries["signin_year_to_download"].insert(0, str(datetime.now().year))
        self.entries["signin_year_to_download"].grid(row=1, column=1, sticky="ew", pady=2)

        ctk.CTkLabel(fields_frame, text="Sleep Time (s):").grid(row=2, column=0, sticky="w", padx=(0, 10), pady=2)
        self.entries["default_sleep_time"] = ctk.CTkEntry(fields_frame, width=60)
        self.entries["default_sleep_time"].insert(0, "3")
        self.entries["default_sleep_time"].grid(row=2, column=1, sticky="w", pady=2)
        ctk.CTkLabel(fields_frame, text="Increase Sleep Time only if pages load slowly and downloads fail.",
                     font=ctk.CTkFont(size=11), text_color="gray").grid(row=3, column=0, columnspan=2, sticky="w")

        return row + 2

    def _build_output_section(self, parent, row):
        label = ctk.CTkLabel(parent, text="Output Directory", font=ctk.CTkFont(size=14, weight="bold"))
        label.grid(row=row, column=0, sticky="w", pady=(10, 2))
        row += 1

        out_frame = ctk.CTkFrame(parent, fg_color="transparent")
        out_frame.grid(row=row, column=0, sticky="ew", pady=(0, 5))
        out_frame.grid_columnconfigure(0, weight=1)

        self.output_dir_entry = ctk.CTkEntry(out_frame, placeholder_text="Select output directory...")
        self.output_dir_entry.grid(row=0, column=0, sticky="ew")
        # Default to the directory containing config.properties
        default_dir = str(SCRIPT_DIR)
        self.output_dir_entry.insert(0, default_dir)

        browse_btn = ctk.CTkButton(out_frame, text="Browse...", width=80, command=self._browse_output_dir)
        browse_btn.grid(row=0, column=1, padx=(5, 0))

        row += 1
        return row

    def _build_advanced_section(self, parent, row):
        self.advanced_toggle_btn = ctk.CTkButton(
            parent, text="> Advanced Settings", anchor="w",
            fg_color="transparent", text_color=("gray10", "gray90"),
            hover_color=("gray80", "gray30"),
            command=self._toggle_advanced
        )
        self.advanced_toggle_btn.grid(row=row, column=0, sticky="ew", pady=(10, 2))
        row += 1

        self.advanced_frame = ctk.CTkFrame(parent)
        self.advanced_frame.grid(row=row, column=0, sticky="ew", pady=(0, 5))
        self.advanced_frame.grid_columnconfigure(1, weight=1)
        self.advanced_frame.grid_remove()  # hidden by default

        advanced_defaults = {
            "page_login": LOGIN_URL,
            "page_checkin": "https://pcfsparkletots.qoqolo.com/cos/o.x?c=/ca4q_pep/check_in&func=recent&selectDate=",
            "page_activities": "https://pcfsparkletots.qoqolo.com/cos/o.x?c=/ca4q_pep/classspace",
            "xpath_signin_table": "//tbody",
        }
        advanced_fields = [
            ("page_login", "Login URL:"),
            ("page_checkin", "Check-in URL:"),
            ("page_activities", "Activities URL:"),
            ("xpath_signin_table", "XPath Signin Table:"),
        ]
        for i, (key, label_text) in enumerate(advanced_fields):
            ctk.CTkLabel(self.advanced_frame, text=label_text).grid(
                row=i, column=0, sticky="w", padx=(10, 10), pady=2
            )
            self.entries[key] = ctk.CTkEntry(self.advanced_frame)
            self.entries[key].insert(0, advanced_defaults.get(key, ""))
            self.entries[key].grid(row=i, column=1, sticky="ew", padx=(0, 10), pady=2)

        row += 1
        return row

    def _build_action_buttons(self, parent, row):
        btn_frame = ctk.CTkFrame(parent, fg_color="transparent")
        btn_frame.grid(row=row, column=0, sticky="ew", pady=(10, 5))
        btn_frame.grid_columnconfigure((0, 1), weight=1)

        self.start_btn = ctk.CTkButton(btn_frame, text="Start Download",
                                       fg_color="green", hover_color="darkgreen",
                                       command=self._start_download)
        self.start_btn.grid(row=0, column=0, padx=5, sticky="ew")

        self.cancel_btn = ctk.CTkButton(btn_frame, text="Cancel",
                                        fg_color="red", hover_color="darkred",
                                        state="disabled", command=self._cancel_download)
        self.cancel_btn.grid(row=0, column=1, padx=5, sticky="ew")

        row += 1
        return row

    def _build_progress_section(self, parent, row):
        prog_frame = ctk.CTkFrame(parent, fg_color="transparent")
        prog_frame.grid(row=row, column=0, sticky="ew", pady=(5, 2))
        prog_frame.grid_columnconfigure(0, weight=1)

        self.progress_bar = ctk.CTkProgressBar(prog_frame)
        self.progress_bar.grid(row=0, column=0, sticky="ew")
        self.progress_bar.set(0)

        self.progress_label = ctk.CTkLabel(prog_frame, text="0%", width=120)
        self.progress_label.grid(row=0, column=1, padx=(10, 0))

        row += 1
        return row

    def _build_log_section(self, parent, row):
        label = ctk.CTkLabel(parent, text="Log Output", font=ctk.CTkFont(size=14, weight="bold"))
        label.grid(row=row, column=0, sticky="w", pady=(10, 2))
        row += 1

        self.log_textbox = ctk.CTkTextbox(parent, height=200, state="disabled")
        self.log_textbox.grid(row=row, column=0, sticky="ew", pady=(0, 10))

        row += 1
        return row

    # ── Config management ────────────────────────────────

    def _load_config(self):
        """Load config from file and populate all GUI fields."""
        try:
            config = load_config(self.config_path)
            self._populate_fields(config)
            self._log(f"Config loaded from {self.config_path}")
        except FileNotFoundError:
            self._log(f"Config file not found at {self.config_path}. Using defaults.")
        except Exception as e:
            self._log(f"Error loading config: {e}")

    def _populate_fields(self, config):
        """Set all entry/checkbox values from config dict."""
        for key, entry in self.entries.items():
            # the year always starts at the current one, not the last one used
            if key in config and key != "signin_year_to_download":
                entry.delete(0, "end")
                entry.insert(0, config[key])

        for key, var in self.check_vars.items():
            if key in config:
                var.set(config[key])

        if "signin_months_to_download" in config:
            saved = config["signin_months_to_download"].split(",")
            self._set_months([int(m) for m in saved if m.strip().isdigit()])

        # Set output directory if stored in config
        if "output_base_dir" in config and config["output_base_dir"]:
            self.output_dir_entry.delete(0, "end")
            self.output_dir_entry.insert(0, config["output_base_dir"])

    def _collect_config(self):
        """Read all entry/checkbox values into a config dict."""
        config = {}
        for key, entry in self.entries.items():
            config[key] = entry.get()
        for key, var in self.check_vars.items():
            config[key] = var.get()
        config["signin_months_to_download"] = ",".join(
            str(m) for m, var in enumerate(self.month_vars, 1) if var.get())
        return config

    def _save_config(self):
        """Persist current GUI fields to config.properties."""
        try:
            config = self._collect_config()
            # Also save the output directory
            config["output_base_dir"] = self.output_dir_entry.get()
            save_config(self.config_path, config)
            self._log(f"Config saved to {self.config_path}")
        except Exception as e:
            self._log(f"Error saving config: {e}")

    # ── UI actions ───────────────────────────────────────

    def _set_months(self, months):
        for m, var in enumerate(self.month_vars, 1):
            var.set(m in months)

    def _check_chrome(self):
        """Show whether Chrome is installed. Returns True if it is."""
        found = find_chrome() is not None
        if found:
            self.chrome_label.configure(text="\u2713 Google Chrome is installed. Nothing else is needed.",
                                        text_color=("#26762b", "#7bc77e"))
            self.chrome_buttons.grid_remove()
        else:
            self.chrome_label.configure(
                text="Google Chrome is required and was not found. Install it, then click Check again.",
                text_color=("#b3261e", "#f2a19b"))
            self.chrome_buttons.grid()
        return found

    def _toggle_password(self):
        current = self.entries["password"].cget("show")
        if current == "*":
            self.entries["password"].configure(show="")
            self.show_pw_btn.configure(text="Hide")
        else:
            self.entries["password"].configure(show="*")
            self.show_pw_btn.configure(text="Show")

    def _toggle_advanced(self):
        if self.advanced_visible:
            self.advanced_frame.grid_remove()
            self.advanced_toggle_btn.configure(text="> Advanced Settings")
        else:
            self.advanced_frame.grid()
            self.advanced_toggle_btn.configure(text="v Advanced Settings")
        self.advanced_visible = not self.advanced_visible

    def _browse_output_dir(self):
        directory = filedialog.askdirectory(
            initialdir=self.output_dir_entry.get() or str(SCRIPT_DIR)
        )
        if directory:
            self.output_dir_entry.delete(0, "end")
            self.output_dir_entry.insert(0, directory)

    # ── Logging and progress (thread-safe) ───────────────

    def _log(self, message):
        """Append a timestamped message to the log textbox. Thread-safe."""
        def _append():
            timestamp = datetime.now().strftime("%H:%M:%S")
            self.log_textbox.configure(state="normal")
            self.log_textbox.insert("end", f"{timestamp} - {message}\n")
            self.log_textbox.see("end")
            self.log_textbox.configure(state="disabled")
        self.after(0, _append)

    def _update_progress(self, current, total, phase=""):
        """Update progress bar. Thread-safe."""
        def _update():
            fraction = current / total if total > 0 else 0
            self.progress_bar.set(fraction)
            pct = f"{int(fraction * 100)}%"
            label = f"{phase} {pct}" if phase else pct
            self.progress_label.configure(text=label)
        self.after(0, _update)

    # ── Download orchestration ───────────────────────────

    def _start_download(self):
        """Collect config, validate, start download in background thread."""
        config = self._collect_config()

        # Validation
        if not self._check_chrome():
            self._log("Error: Google Chrome is not installed.")
            return
        if not config.get("username"):
            self._log("Error: Username is required.")
            return
        if not config.get("password"):
            self._log("Error: Password is required.")
            return
        if not config["childname"].strip():
            self._log("Error: Child Name is required.")
            return
        try:
            int(config.get("default_sleep_time", "3"))
        except ValueError:
            self._log("Error: Sleep Time must be a number.")
            return
        if not (config["signin_year_to_download"].isdigit() and len(config["signin_year_to_download"]) == 4):
            self._log("Error: Year must be 4 digits.")
            return
        if config["download_checkin"] == "yes" and not config["signin_months_to_download"]:
            self._log("Error: Tick at least one month, or untick Check-in/out photos.")
            return

        # Save config before starting
        self._save_config()

        # Reset UI state
        self.cancel_event.clear()
        self.start_btn.configure(state="disabled")
        self.cancel_btn.configure(state="normal")
        self.progress_bar.set(0)
        self.progress_label.configure(text="0%")

        # Clear log
        self.log_textbox.configure(state="normal")
        self.log_textbox.delete("0.0", "end")
        self.log_textbox.configure(state="disabled")

        base_dir = self.output_dir_entry.get() or str(SCRIPT_DIR)

        self.download_thread = threading.Thread(
            target=self._download_worker,
            args=(config, base_dir),
            daemon=True,
        )
        self.download_thread.start()

    def _download_worker(self, config, base_dir):
        """Runs in background thread. Calls refactored downloader functions."""
        try:
            self._log("Launching Chrome browser...")
            driver = create_driver()

            try:
                run_downloads(driver, config, base_dir, log_fn=self._log,
                              progress_fn=self._update_progress, cancel_event=self.cancel_event)
                if self.cancel_event.is_set():
                    self._log("Download cancelled by user.")
                else:
                    self._log("All downloads complete!")
                    self._update_progress(1, 1)
            finally:
                driver.quit()
                self._log("Browser closed.")

        except Exception as e:
            self._log(f"Error: {e}")
            traceback.print_exc()
        finally:
            self.after(0, self._download_finished)

    def _download_finished(self):
        """Re-enable UI after download completes or fails."""
        self.start_btn.configure(state="normal")
        self.cancel_btn.configure(state="disabled")

    def _cancel_download(self):
        """Set cancel event. Download loops check this between iterations."""
        self.cancel_event.set()
        self._log("Cancellation requested... will stop after current operation.")

    def _on_close(self):
        """Handle window close: cancel download, wait briefly for cleanup, then destroy."""
        self.cancel_event.set()
        if self.download_thread and self.download_thread.is_alive():
            # Give the download thread a moment to quit the browser
            self.download_thread.join(timeout=3)
        self.destroy()


def main():
    ctk.set_appearance_mode("System")
    ctk.set_default_color_theme("blue")
    app = QoqoloDownloaderApp()
    app.protocol("WM_DELETE_WINDOW", app._on_close)
    app.mainloop()


if __name__ == "__main__":
    main()
