"""Vizualizacija EKG signala s detekcijom R-vrhova i izračunom BPM-a."""

import sqlite3
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk
import numpy as np
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

from backend.ecg_analyzer import calculate_bpm, detect_r_peaks
from backend.ecg_loader import WFDB_EXTENSIONS, get_ecg_summary
from backend.signal_processor import process_record_signals
from database import db_manager

SIGNAL_FILTERED = "Filtrirani"
SIGNAL_RAW = "Sirovi"
WINDOW_OPTIONS = {"5 s": 5, "10 s": 10, "30 s": 30, "60 s": 60}
DEFAULT_WINDOW = "10 s"

# ispod ovog trajanja BPM nije pouzdan (premalo otkucaja)
MIN_ANALYSIS_SECONDS = 2.0

NO_RECORDS = "Nema povezanih zapisa"
PICK_RECORD = "Odaberite zapis pacijenta…"

# boje odgovaraju CTkFrame temi (gray86 / gray17)
PLOT_COLORS = {
    "Light": {
        "figure": "#dbdbdb",
        "axes": "#f7f7f7",
        "text": "#1a1a1a",
        "grid": "#c8c8c8",
        "signal": "#2b2b2b",
        "peaks": "#1f4fd1",
    },
    "Dark": {
        "figure": "#2b2b2b",
        "axes": "#1e1e1e",
        "text": "#dcdcdc",
        "grid": "#3c3c3c",
        "signal": "#d0d0d0",
        "peaks": "#4a9eff",
    },
}


class ECGView(ctk.CTkFrame):
    """Ekran za prikaz i analizu EKG zapisa."""

    def __init__(self, master, **kwargs):
        super().__init__(master, **kwargs)
        self.record_name = None
        self.fs = None
        self.t = None
        self.raw = None
        self.filtered = None
        self.r_peaks = np.array([], dtype=int)
        self.start_s = 0.0
        self.db_records = {}

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        title = ctk.CTkLabel(self, text="📈 Analiza EKG-a", font=ctk.CTkFont(size=24, weight="bold"))
        title.grid(row=0, column=0, padx=20, pady=(20, 10), sticky="w")

        self._build_controls()
        self._build_stats()
        self._build_plot()
        self._build_footer()
        self.refresh_records()
        self._redraw()

    # izgled

    def _build_controls(self):
        """Odabir datoteke ili zapisa iz baze te opcije prikaza."""
        controls = ctk.CTkFrame(self)
        controls.grid(row=1, column=0, padx=20, pady=(0, 10), sticky="ew")
        controls.grid_columnconfigure(1, weight=1)

        ctk.CTkButton(controls, text="Odaberi EKG datoteku (.dat/.hea)", command=self.choose_file).grid(
            row=0, column=0, padx=(15, 10), pady=(15, 5), sticky="w"
        )
        self.record_menu = ctk.CTkOptionMenu(
            controls, values=[NO_RECORDS], command=self._on_record_selected, dynamic_resizing=False
        )
        self.record_menu.grid(row=0, column=1, padx=10, pady=(15, 5), sticky="ew")
        ctk.CTkButton(controls, text="Osvježi", width=90, command=self.refresh_records).grid(
            row=0, column=2, padx=(10, 15), pady=(15, 5), sticky="e"
        )

        options = ctk.CTkFrame(controls, fg_color="transparent")
        options.grid(row=1, column=0, columnspan=3, padx=15, pady=(5, 15), sticky="ew")

        ctk.CTkLabel(options, text="Signal:").pack(side="left")
        self.signal_switch = ctk.CTkSegmentedButton(
            options, values=[SIGNAL_FILTERED, SIGNAL_RAW], command=lambda _: self._redraw()
        )
        self.signal_switch.set(SIGNAL_FILTERED)
        self.signal_switch.pack(side="left", padx=(8, 20))

        ctk.CTkLabel(options, text="Prozor:").pack(side="left")
        self.window_menu = ctk.CTkOptionMenu(
            options, values=list(WINDOW_OPTIONS), width=80, command=lambda _: self._on_window_changed()
        )
        self.window_menu.set(DEFAULT_WINDOW)
        self.window_menu.pack(side="left", padx=(8, 0))

    def _build_stats(self):
        """Kartice s BPM-om, brojem R-vrhova i podatcima o zapisu."""
        stats = ctk.CTkFrame(self, fg_color="transparent")
        stats.grid(row=2, column=0, padx=20, pady=(0, 10), sticky="ew")
        stats.grid_columnconfigure((0, 1, 2), weight=1, uniform="stats")

        self.bpm_label = self._add_card(stats, 0, "Prosječni BPM")
        self.peaks_label = self._add_card(stats, 1, "Detektirani R-vrhovi")
        self.record_label = self._add_card(stats, 2, "Zapis")

    def _add_card(self, parent, column, caption):
        """Dodaje karticu s natpisom i vraća oznaku za vrijednost."""
        card = ctk.CTkFrame(parent)
        card.grid(row=0, column=column, padx=(0 if column == 0 else 5, 0 if column == 2 else 5), sticky="ew")
        ctk.CTkLabel(card, text=caption, text_color=("gray30", "gray70")).pack(padx=15, pady=(10, 0), anchor="w")
        value = ctk.CTkLabel(card, text="—", font=ctk.CTkFont(size=22, weight="bold"), anchor="w")
        value.pack(padx=15, pady=(0, 10), anchor="w", fill="x")
        return value

    def _build_plot(self):
        """Matplotlib platno unutar okvira koji prati veličinu prozora."""
        plot_frame = ctk.CTkFrame(self)
        plot_frame.grid(row=3, column=0, padx=20, pady=(0, 5), sticky="nsew")
        plot_frame.grid_columnconfigure(0, weight=1)
        plot_frame.grid_rowconfigure(0, weight=1)

        # Figure umjesto pyplota: nema globalnog registra figura, pa nema ni curenja
        self.fig = Figure(figsize=(8, 3), dpi=100, layout="constrained")
        self.ax = self.fig.add_subplot()
        self.canvas = FigureCanvasTkAgg(self.fig, master=plot_frame)
        self.canvas.get_tk_widget().grid(row=0, column=0, padx=8, pady=8, sticky="nsew")

    def _build_footer(self):
        """Klizač za pomicanje prozora i statusna poruka."""
        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.grid(row=4, column=0, padx=20, pady=(0, 15), sticky="ew")
        footer.grid_columnconfigure(1, weight=1)

        self.position_label = ctk.CTkLabel(footer, text="Početak: 0.0 s", width=120, anchor="w")
        self.position_label.grid(row=0, column=0, sticky="w")
        self.position_slider = ctk.CTkSlider(footer, from_=0, to=1, command=self._on_slider)
        self.position_slider.set(0)
        self.position_slider.grid(row=0, column=1, padx=(10, 0), sticky="ew")

        self.status_label = ctk.CTkLabel(footer, text="Učitajte EKG zapis.", anchor="w", wraplength=900)
        self.status_label.grid(row=1, column=0, columnspan=2, pady=(5, 0), sticky="ew")

    # zapisi iz baze

    def on_show(self):
        """Poziva ga glavni prozor pri prikazu ekrana."""
        self.refresh_records()

    def refresh_records(self):
        """Puni izbornik EKG zapisima svih pacijenata iz baze."""
        records = {}
        try:
            for patient in db_manager.get_all_patients():
                name = f"{patient['first_name']} {patient['last_name']}"
                for record in db_manager.get_patient_records(patient["id"]):
                    label = f"{name} – {Path(record['file_path']).name} (#{record['id']})"
                    records[label] = Path(record["file_path"])
        except sqlite3.Error as e:
            self._set_status(f"Zapise iz baze nije moguće učitati: {e}", error=True)

        self.db_records = records
        current = self.record_menu.get()
        if records:
            self.record_menu.configure(values=list(records), state="normal")
            self.record_menu.set(current if current in records else PICK_RECORD)
        else:
            self.record_menu.configure(values=[NO_RECORDS], state="disabled")
            self.record_menu.set(NO_RECORDS)

    def _on_record_selected(self, label):
        path = self.db_records.get(label)
        if path is not None:
            self.load_record(path)

    # učitavanje i analiza

    def choose_file(self):
        """Otvara dijalog za odabir PhysioNet EKG datoteke i odmah je učitava."""
        file_path = filedialog.askopenfilename(
            title="Odaberi EKG zapis",
            filetypes=[("PhysioNet EKG", "*.dat *.hea")],
        )
        if not file_path:
            return
        if self.db_records:
            self.record_menu.set(PICK_RECORD)
        self.load_record(Path(file_path))

    def load_record(self, file_path):
        """Učitava zapis, filtrira ga, detektira R-vrhove i iscrtava signal."""
        if file_path is None or not str(file_path).strip():
            self._set_status("Putanja do EKG zapisa nije zadana.", error=True)
            return
        path = Path(file_path)
        # wfdb očekuje naziv zapisa bez ekstenzije (npr. data/100)
        if path.suffix.lower() in WFDB_EXTENSIONS:
            path = path.with_suffix("")

        try:
            summary = get_ecg_summary(path)
            fs = summary["sample_rate"]
            signals = process_record_signals(summary)
            raw, filtered = signals["raw"], signals["filtered"]
            if raw.size < 2 or filtered.size != raw.size:
                raise ValueError("Zapis ne sadrži dovoljno uzoraka za prikaz.")
            r_peaks = detect_r_peaks(filtered, fs)
            bpm = calculate_bpm(r_peaks, fs)
        except (OSError, ValueError) as e:
            self._set_status(f"Zapis nije moguće učitati: {e}", error=True)
            messagebox.showerror("Greška pri učitavanju", str(e))
            return

        self.record_name = summary["record_name"]
        self.fs = fs
        self.raw = raw
        self.filtered = filtered
        self.t = np.arange(len(raw)) / fs
        self.r_peaks = np.asarray(r_peaks, dtype=int)
        self.start_s = 0.0

        duration = len(raw) / fs
        self.bpm_label.configure(text="—" if bpm is None else f"{bpm:.1f} BPM")
        self.peaks_label.configure(text=str(self.r_peaks.size))
        self.record_label.configure(text=f"{self.record_name}  ·  {fs:g} Hz  ·  {duration:.1f} s")

        if duration < MIN_ANALYSIS_SECONDS:
            self._set_status(f"Signal traje samo {duration:.2f} s – prekratak je za pouzdanu analizu.", error=True)
        elif self.r_peaks.size == 0:
            self._set_status("Nisu detektirani R-vrhovi – BPM nije moguće izračunati.", error=True)
        elif bpm is None:
            self._set_status("Detektiran je samo jedan R-vrh – za BPM su potrebna barem dva.", error=True)
        else:
            self._set_status(f"Zapis '{self.record_name}' učitan i analiziran.")

        self._update_slider()
        self._redraw()

    # prikaz

    def _window_seconds(self):
        return WINDOW_OPTIONS.get(self.window_menu.get(), WINDOW_OPTIONS[DEFAULT_WINDOW])

    def _max_start(self):
        if self.t is None:
            return 0.0
        return max(0.0, len(self.t) / self.fs - self._window_seconds())

    def _update_slider(self):
        """Prilagođava raspon klizača trajanju zapisa i širini prozora."""
        max_start = self._max_start()
        self.start_s = min(self.start_s, max_start)
        if max_start > 0:
            self.position_slider.configure(from_=0, to=max_start, state="normal")
            self.position_slider.set(self.start_s)
        else:
            # CTkSlider ne podržava from_ == to
            self.position_slider.configure(from_=0, to=1, state="disabled")
            self.position_slider.set(0)
        self.position_label.configure(text=f"Početak: {self.start_s:.1f} s")

    def _on_slider(self, value):
        self.start_s = float(value)
        self.position_label.configure(text=f"Početak: {self.start_s:.1f} s")
        self._redraw()

    def _on_window_changed(self):
        self._update_slider()
        self._redraw()

    def _redraw(self):
        """Čisti osi i ponovno iscrtava trenutni prozor signala."""
        colors = PLOT_COLORS["Dark" if ctk.get_appearance_mode() == "Dark" else "Light"]
        ax = self.ax
        ax.clear()
        self.fig.set_facecolor(colors["figure"])
        ax.set_facecolor(colors["axes"])
        for spine in ax.spines.values():
            spine.set_color(colors["grid"])
        ax.tick_params(colors=colors["text"])

        if self.t is None:
            ax.set_xticks([])
            ax.set_yticks([])
            ax.text(
                0.5, 0.5, "Odaberite EKG datoteku ili zapis pacijenta",
                ha="center", va="center", transform=ax.transAxes, color=colors["text"], fontsize=12,
            )
            self.canvas.draw_idle()
            return

        show_raw = self.signal_switch.get() == SIGNAL_RAW
        signal = self.raw if show_raw else self.filtered
        window = self._window_seconds()
        start = int(round(self.start_s * self.fs))
        stop = min(len(signal), start + int(round(window * self.fs)))

        ax.plot(
            self.t[start:stop], signal[start:stop], color=colors["signal"], linewidth=0.8,
            label="Sirovi signal" if show_raw else "Filtrirani signal",
        )
        peaks = self.r_peaks[(self.r_peaks >= start) & (self.r_peaks < stop)]
        if peaks.size:
            ax.plot(
                self.t[peaks], signal[peaks], "o", color=colors["peaks"], markersize=5,
                linestyle="none", label="R-vrhovi",
            )

        ax.set_xlim(self.t[start], self.t[start] + window)
        ax.set_xlabel("Vrijeme [s]", color=colors["text"])
        ax.set_ylabel("Amplituda [mV]", color=colors["text"])
        ax.set_title(f"Zapis {self.record_name}", color=colors["text"])
        ax.grid(True, color=colors["grid"], linewidth=0.6)
        legend = ax.legend(loc="upper right", facecolor=colors["axes"], edgecolor=colors["grid"])
        for text in legend.get_texts():
            text.set_color(colors["text"])
        self.canvas.draw_idle()

    def _set_status(self, text, error=False):
        self.status_label.configure(
            text=text, text_color=("#B3261E", "#F2766B") if error else ("gray10", "gray90")
        )

    def _set_appearance_mode(self, mode_string):
        """Poziva ga CustomTkinter pri promjeni teme – boje grafikona prate temu."""
        super()._set_appearance_mode(mode_string)
        if hasattr(self, "canvas"):
            self._redraw()
