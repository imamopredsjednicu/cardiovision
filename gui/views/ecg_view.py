"""Vizualizacija EKG signala s detekcijom R-vrhova i izračunom BPM-a."""

import sqlite3
import tempfile
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk
import numpy as np
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

from backend.arrhythmia_classifier import detect_arrhythmias, label_peaks_from_annotations
from backend.ecg_analyzer import calculate_bpm, detect_r_peaks
from backend.ecg_loader import WFDB_EXTENSIONS, get_ecg_summary, load_ecg_annotations
from backend.pdf_generator import generate_pdf_report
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
NO_ARRHYTHMIAS = "Nema aritmija"
# dulji popis bi usporio padajući izbornik, ostale aritmije dostupne su gumbima
MAX_LISTED_ARRHYTHMIAS = 200

# boje odgovaraju CTkFrame temi (gray86 / gray17)
PLOT_COLORS = {
    "Light": {
        "figure": "#dbdbdb",
        "axes": "#f7f7f7",
        "text": "#1a1a1a",
        "grid": "#c8c8c8",
        "signal": "#2b2b2b",
        "peaks": "#1f4fd1",
        "arrhythmia": "#d62728",
    },
    "Dark": {
        "figure": "#2b2b2b",
        "axes": "#1e1e1e",
        "text": "#dcdcdc",
        "grid": "#3c3c3c",
        "signal": "#d0d0d0",
        "peaks": "#4a9eff",
        "arrhythmia": "#ff5c5c",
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
        self.arrhythmic = np.array([], dtype=bool)
        self.bpm = None
        self.arrhythmia_ratio = None
        self.accuracy = None
        self.patient = None
        self.start_s = 0.0
        self.db_records = {}
        self.arrhythmia_times = np.array([])
        # indeks zadnje prikazane aritmije, -1 znači "prije prve"
        self.arrhythmia_cursor = -1
        self.arrhythmia_choices = {}
        # sažetak zadnje uspješne analize za nadzornu ploču
        self.last_analysis = None

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        title = ctk.CTkLabel(self, text="📈 Analiza EKG-a", font=ctk.CTkFont(size=24, weight="bold"))
        title.grid(row=0, column=0, padx=20, pady=(20, 10), sticky="w")

        self._build_controls()
        self._build_stats()
        self._build_plot()
        self._build_arrhythmia_nav()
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
        """Kartice s BPM-om, brojem R-vrhova, podatcima o zapisu i rezultatima klasifikacije."""
        stats = ctk.CTkFrame(self, fg_color="transparent")
        stats.grid(row=2, column=0, padx=20, pady=(0, 10), sticky="ew")
        stats.grid_columnconfigure((0, 1, 2), weight=1, uniform="stats")

        self.bpm_label = self._add_card(stats, 0, "Prosječni BPM")
        self.peaks_label = self._add_card(stats, 1, "Detektirani R-vrhovi")
        self.record_label = self._add_card(stats, 2, "Zapis")
        self.ratio_label = self._add_card(stats, 0, "Udio aritmičnih otkucaja", row=1)
        self.beats_label = self._add_card(stats, 1, "Normalni / aritmični otkucaji", row=1)
        self.accuracy_label = self._add_card(stats, 2, "Točnost analize", row=1)
        self.accuracy_note = ctk.CTkLabel(
            self.accuracy_label.master, text="", text_color=("gray30", "gray70"), anchor="w",
            font=ctk.CTkFont(size=11),
        )
        self.accuracy_note.pack(padx=15, pady=(0, 8), anchor="w", fill="x")

    def _add_card(self, parent, column, caption, row=0):
        """Dodaje karticu s natpisom i vraća oznaku za vrijednost."""
        card = ctk.CTkFrame(parent)
        card.grid(
            row=row, column=column, padx=(0 if column == 0 else 5, 0 if column == 2 else 5),
            pady=(0 if row == 0 else 10, 0), sticky="nsew",
        )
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

    def _build_arrhythmia_nav(self):
        """Gumbi i popis za skok na detektirane aritmije te sažetak trenutnog prozora."""
        nav = ctk.CTkFrame(self, fg_color="transparent")
        nav.grid(row=4, column=0, padx=20, pady=(0, 5), sticky="ew")
        nav.grid_columnconfigure(3, weight=1)

        self.prev_button = ctk.CTkButton(
            nav, text="◀ Prethodna", width=110, state="disabled", command=self.previous_arrhythmia
        )
        self.prev_button.grid(row=0, column=0, padx=(0, 5), sticky="w")
        self.next_button = ctk.CTkButton(
            nav, text="Sljedeća aritmija ▶", width=150, state="disabled", command=self.next_arrhythmia
        )
        self.next_button.grid(row=0, column=1, padx=5, sticky="w")
        self.arrhythmia_menu = ctk.CTkOptionMenu(
            nav, values=[NO_ARRHYTHMIAS], width=190, state="disabled", dynamic_resizing=False,
            command=self._on_arrhythmia_selected,
        )
        self.arrhythmia_menu.set(NO_ARRHYTHMIAS)
        self.arrhythmia_menu.grid(row=0, column=2, padx=5, sticky="w")

        self.window_label = ctk.CTkLabel(nav, text="", anchor="w")
        self.window_label.grid(row=0, column=3, padx=(10, 0), sticky="ew")

    def _build_footer(self):
        """Klizač za pomicanje prozora, statusna poruka i izvoz PDF nalaza."""
        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.grid(row=5, column=0, padx=20, pady=(0, 15), sticky="ew")
        footer.grid_columnconfigure(1, weight=1)

        self.position_label = ctk.CTkLabel(footer, text="Početak: 0.0 s", width=120, anchor="w")
        self.position_label.grid(row=0, column=0, sticky="w")
        self.position_slider = ctk.CTkSlider(footer, from_=0, to=1, command=self._on_slider)
        self.position_slider.set(0)
        self.position_slider.grid(row=0, column=1, padx=(10, 0), sticky="ew")

        self.status_label = ctk.CTkLabel(footer, text="Učitajte EKG zapis.", anchor="w", wraplength=900)
        self.status_label.grid(row=1, column=0, columnspan=2, pady=(5, 0), sticky="ew")

        self.export_button = ctk.CTkButton(
            footer, text="Izvezi PDF nalaz", width=150, state="disabled", command=self.export_pdf
        )
        self.export_button.grid(row=0, column=2, rowspan=2, padx=(15, 0), sticky="e")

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
                    records[label] = (Path(record["file_path"]), dict(patient))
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
        entry = self.db_records.get(label)
        if entry is not None:
            path, patient = entry
            self.load_record(path, patient)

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

    def load_record(self, file_path, patient=None):
        """Učitava zapis, filtrira ga, detektira R-vrhove i aritmije te iscrtava signal.
        patient je redak iz baze (rječnik) ili None za datoteku bez pacijenta.
        """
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
            r_peaks = np.asarray(detect_r_peaks(filtered, fs), dtype=int)
            bpm = calculate_bpm(r_peaks, fs)
            arrhythmic_samples, ratio = detect_arrhythmias(filtered, r_peaks, fs)
        except (OSError, ValueError) as e:
            self._set_status(f"Zapis nije moguće učitati: {e}", error=True)
            messagebox.showerror("Greška pri učitavanju", str(e))
            return

        self.record_name = summary["record_name"]
        self.fs = fs
        self.raw = raw
        self.filtered = filtered
        self.t = np.arange(len(raw)) / fs
        self.r_peaks = r_peaks
        self.arrhythmic = np.isin(r_peaks, arrhythmic_samples)
        self.bpm = bpm
        # s manje od dva vrha klasifikator vraća 0.0, što nije stvarni rezultat
        self.arrhythmia_ratio = ratio if r_peaks.size >= 2 else None
        self.accuracy, accuracy_note = self._estimate_accuracy(path)
        self.patient = patient
        self.start_s = 0.0
        self.arrhythmia_times = np.sort(self.t[self.r_peaks[self.arrhythmic]])
        self.arrhythmia_cursor = -1
        self.last_analysis = {
            "record_name": self.record_name,
            "patient_name": f"{patient['first_name']} {patient['last_name']}" if patient else None,
            "bpm": bpm,
            "total_beats": int(self.r_peaks.size),
            "arrhythmic_beats": int(self.arrhythmic.sum()),
            "arrhythmia_ratio": self.arrhythmia_ratio,
            "accuracy": self.accuracy,
            "analyzed_at": datetime.now(),
        }

        duration = len(raw) / fs
        self.bpm_label.configure(text="—" if bpm is None else f"{bpm:.1f} BPM")
        self.peaks_label.configure(text=str(self.r_peaks.size))
        self.record_label.configure(text=f"{self.record_name}  ·  {fs:g} Hz  ·  {duration:.1f} s")
        self._update_classification_cards(accuracy_note)
        self._update_arrhythmia_nav()
        self.export_button.configure(state="normal")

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

    def _estimate_accuracy(self, path):
        """Uspoređuje klasifikaciju s referentnim anotacijama (.atr) zapisa.
        Vraća (točnost 0 - 1 ili None, objašnjenje za prikaz).
        """
        if self.r_peaks.size < 2:
            return None, "premalo otkucaja za klasifikaciju"
        annotations = load_ecg_annotations(path)
        if annotations is None:
            return None, "nema referentnih anotacija (.atr) – procjena nije moguća"
        try:
            labels = label_peaks_from_annotations(self.r_peaks, annotations, self.fs)
        except ValueError as e:
            return None, f"neispravne anotacije: {e}"
        known = labels >= 0
        if not known.any():
            return None, "anotacije se ne poklapaju s detektiranim vrhovima"
        accuracy = float(np.mean(self.arrhythmic[known] == labels[known].astype(bool)))
        return accuracy, f"prema anotacijama, {int(known.sum())} od {self.r_peaks.size} otkucaja"

    def _update_classification_cards(self, accuracy_note):
        n_arrhythmic = int(self.arrhythmic.sum())
        n_normal = self.r_peaks.size - n_arrhythmic
        self.ratio_label.configure(
            text="—" if self.arrhythmia_ratio is None else f"{self.arrhythmia_ratio * 100:.2f} %",
            text_color=("#B3261E", "#F2766B") if n_arrhythmic else ("gray10", "gray90"),
        )
        self.beats_label.configure(text=f"{n_normal} N  /  {n_arrhythmic} A")
        self.accuracy_label.configure(text="—" if self.accuracy is None else f"{self.accuracy * 100:.1f} %")
        self.accuracy_note.configure(text=accuracy_note)

    # navigacija po aritmijama

    def _update_arrhythmia_nav(self):
        """Puni popis vremena aritmija i (de)aktivira gumbe za skok."""
        times = self.arrhythmia_times
        state = "normal" if times.size else "disabled"
        self.prev_button.configure(state=state)
        self.next_button.configure(state=state)

        listed = times[:MAX_LISTED_ARRHYTHMIAS]
        self.arrhythmia_choices = {f"{i + 1}. {t:.2f} s": i for i, t in enumerate(listed)}
        if self.arrhythmia_choices:
            self.arrhythmia_menu.configure(values=list(self.arrhythmia_choices), state="normal")
        else:
            self.arrhythmia_menu.configure(values=[NO_ARRHYTHMIAS], state="disabled")
        self._sync_arrhythmia_menu()

    def _sync_arrhythmia_menu(self, show_selected=True):
        """Prikazuje odabranu aritmiju u popisu ili sažetak popisa."""
        n = self.arrhythmia_times.size
        if n == 0:
            self.arrhythmia_menu.set(NO_ARRHYTHMIAS)
        elif show_selected and 0 <= self.arrhythmia_cursor < len(self.arrhythmia_choices):
            self.arrhythmia_menu.set(list(self.arrhythmia_choices)[self.arrhythmia_cursor])
        elif n > MAX_LISTED_ARRHYTHMIAS:
            self.arrhythmia_menu.set(f"Aritmije (prvih {MAX_LISTED_ARRHYTHMIAS} od {n})")
        else:
            self.arrhythmia_menu.set(f"Aritmije ({n})…")

    def _on_arrhythmia_selected(self, label):
        index = self.arrhythmia_choices.get(label)
        if index is not None:
            self._jump_to_arrhythmia(index)

    def next_arrhythmia(self):
        n = self.arrhythmia_times.size
        if n:
            index = self.arrhythmia_cursor + 1
            self._jump_to_arrhythmia(index % n, wrapped=index >= n)

    def previous_arrhythmia(self):
        n = self.arrhythmia_times.size
        if n:
            index = self.arrhythmia_cursor - 1
            self._jump_to_arrhythmia(index % n, wrapped=index < 0)

    def _jump_to_arrhythmia(self, index, wrapped=False):
        """Centrira prozor prikaza na aritmiju s danim indeksom."""
        self.arrhythmia_cursor = index
        center = float(self.arrhythmia_times[index])
        self.start_s = min(max(0.0, center - self._window_seconds() / 2), self._max_start())
        self._update_slider()
        self._redraw()
        self._sync_arrhythmia_menu()
        note = ""
        if wrapped:
            note = "  (ponovno od početka zapisa)" if index == 0 else "  (ponovno od kraja zapisa)"
        self._set_status(f"Aritmija {index + 1} od {self.arrhythmia_times.size} na {center:.2f} s.{note}")

    def _update_window_label(self, start, stop):
        """Ispisuje broj N/A otkucaja u prikazanom prozoru i u cijelom zapisu."""
        if self.t is None:
            self.window_label.configure(text="")
            return
        in_window = (self.r_peaks >= start) & (self.r_peaks < stop)
        window_a = int((in_window & self.arrhythmic).sum())
        window_n = int(in_window.sum()) - window_a
        total_a = int(self.arrhythmic.sum())
        total_n = self.r_peaks.size - total_a
        span = f"{start / self.fs:.1f}–{stop / self.fs:.1f} s"
        totals = f"ukupno {total_n} N / {total_a} A"

        if total_a == 0:
            text, color = f"U zapisu nisu detektirane aritmije  ·  {totals}", ("gray10", "gray90")
        elif window_a == 0:
            text, color = f"U prozoru {span} nema aritmija ({window_n} N)  ·  {totals}", ("gray30", "gray70")
        else:
            text, color = f"U prozoru {span}: {window_n} N / {window_a} A  ·  {totals}", ("#B3261E", "#F2766B")
        self.window_label.configure(text=text, text_color=color)

    # izvoz

    def export_pdf(self):
        """Sprema trenutni grafikon u privremenu sliku i izvozi PDF nalaz."""
        if self.t is None:
            messagebox.showwarning("Nema analize", "Najprije učitajte i analizirajte EKG zapis.")
            return
        if self.patient is None and not messagebox.askyesno(
            "Nema pacijenta",
            "Zapis nije povezan s pacijentom, pa će podatci o pacijentu u nalazu biti prazni.\n"
            "Želite li ipak izvesti nalaz?",
        ):
            return

        file_path = filedialog.asksaveasfilename(
            title="Spremi PDF nalaz",
            defaultextension=".pdf",
            filetypes=[("PDF dokument", "*.pdf")],
            initialfile=f"nalaz_{self.record_name}.pdf",
        )
        if not file_path:
            return

        analysis = {
            "bpm": self.bpm,
            "total_beats": int(self.r_peaks.size),
            "arrhythmia_ratio": self.arrhythmia_ratio,
        }
        try:
            with tempfile.TemporaryDirectory(prefix="cardiovision_") as tmp_dir:
                graph_path = Path(tmp_dir) / "ekg_graf.png"
                # nalaz se ispisuje, pa se grafikon uvijek sprema u svijetloj temi
                self._redraw(mode="Light")
                try:
                    self.fig.savefig(graph_path, dpi=150, facecolor=self.fig.get_facecolor())
                finally:
                    self._redraw()
                output = generate_pdf_report(self.patient or {}, analysis, graph_path, Path(file_path))
        except Exception as e:  # granica sučelja: svaka greška ide korisniku, a ne u konzolu
            self._set_status(f"PDF nalaz nije moguće izvesti: {e}", error=True)
            messagebox.showerror("Greška pri izvozu", f"PDF nalaz nije moguće izvesti:\n{e}")
            return

        self._set_status(f"PDF nalaz spremljen: {output}")
        messagebox.showinfo("Nalaz izvezen", f"PDF nalaz spremljen je u:\n{output}")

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
        # "sljedeća" nakon ručnog pomaka kreće od prve aritmije u prozoru ili iza njega
        self.arrhythmia_cursor = int(np.searchsorted(self.arrhythmia_times, self.start_s)) - 1
        self._sync_arrhythmia_menu(show_selected=False)
        self.position_label.configure(text=f"Početak: {self.start_s:.1f} s")
        self._redraw()

    def _on_window_changed(self):
        self._update_slider()
        self._redraw()

    def _redraw(self, mode=None):
        """Čisti osi i ponovno iscrtava trenutni prozor signala (mode: "Light"/"Dark", zadano tema)."""
        mode = mode or ctk.get_appearance_mode()
        colors = PLOT_COLORS["Dark" if mode == "Dark" else "Light"]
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
            self._update_window_label(0, 0)
            self.canvas.draw_idle()
            return

        show_raw = self.signal_switch.get() == SIGNAL_RAW
        signal = self.raw if show_raw else self.filtered
        window = self._window_seconds()
        start = int(round(self.start_s * self.fs))
        stop = min(len(signal), start + int(round(window * self.fs)))

        ax.plot(
            self.t[start:stop], signal[start:stop], color=colors["signal"], linewidth=0.8,
            label="Sirovi signal" if show_raw else "Filtrirani signal", zorder=2,
        )
        in_window = (self.r_peaks >= start) & (self.r_peaks < stop)
        normal = self.r_peaks[in_window & ~self.arrhythmic]
        arrhythmic = self.r_peaks[in_window & self.arrhythmic]
        n_arrhythmic = int(self.arrhythmic.sum())
        if arrhythmic.size:
            # blaga okomita traka ističe aritmiju i kad je vrh prekriven signalom
            ax.vlines(
                self.t[arrhythmic], 0, 1, transform=ax.get_xaxis_transform(), colors=colors["arrhythmia"],
                alpha=0.18, linewidth=6, zorder=1,
            )
        # obje se serije crtaju i kad su prazne kako bi legenda uvijek objašnjavala boje
        ax.plot(
            self.t[normal], signal[normal], "o", color=colors["peaks"], markersize=5,
            linestyle="none", label=f"Normalni otkucaji – N ({self.r_peaks.size - n_arrhythmic})", zorder=3,
        )
        ax.plot(
            self.t[arrhythmic], signal[arrhythmic], "o", color=colors["arrhythmia"], markersize=7,
            markeredgecolor=colors["text"], markeredgewidth=0.6, linestyle="none",
            label=f"Aritmični otkucaji – A ({n_arrhythmic})", zorder=5,
        )
        self._update_window_label(start, stop)

        ax.set_xlim(self.t[start], self.t[start] + window)
        ax.set_xlabel("Vrijeme [s]", color=colors["text"])
        ax.set_ylabel("Amplituda [mV]", color=colors["text"])
        title = f"Zapis {self.record_name}"
        if self.arrhythmia_ratio is not None:
            title += f"  ·  aritmije {self.arrhythmia_ratio * 100:.2f} %"
        if self.accuracy is not None:
            title += f"  ·  točnost {self.accuracy * 100:.1f} %"
        ax.set_title(title, color=colors["text"])
        ax.grid(True, color=colors["grid"], linewidth=0.6)
        legend = ax.legend(loc="upper right", facecolor=colors["axes"], edgecolor=colors["grid"])
        legend.set_zorder(10)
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
