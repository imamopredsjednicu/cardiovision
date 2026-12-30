"""Nadzorna ploča: sažetak baze, zadnja analiza i brza navigacija."""

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import customtkinter as ctk

from database import db_manager

MUTED_TEXT = ("gray30", "gray70")
NORMAL_TEXT = ("gray10", "gray90")
ERROR_TEXT = ("#B3261E", "#F2766B")


def _format_db_timestamp(value):
    """SQLite CURRENT_TIMESTAMP sprema UTC vrijeme – pretvara ga u lokalno za prikaz."""
    try:
        utc = datetime.strptime(value, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return value or "—"
    return f"{utc.astimezone():%d.%m.%Y. %H:%M}"


class DashboardView(ctk.CTkFrame):
    """Početni ekran aplikacije.
    navigate(name) prebacuje na drugi ekran, a get_last_analysis() vraća rječnik
    zadnje analize iz ekrana Analiza EKG-a ili None.
    """

    def __init__(self, master, navigate=None, get_last_analysis=None, **kwargs):
        super().__init__(master, **kwargs)
        self.navigate = navigate
        self.get_last_analysis = get_last_analysis

        self.grid_columnconfigure(0, weight=1)

        title = ctk.CTkLabel(self, text="📊 Dashboard", font=ctk.CTkFont(size=24, weight="bold"))
        title.grid(row=0, column=0, padx=20, pady=(20, 0), sticky="w")
        ctk.CTkLabel(self, text="Sažetak baze podataka i zadnje analize EKG-a", text_color=MUTED_TEXT).grid(
            row=1, column=0, padx=20, pady=(0, 15), sticky="w"
        )

        self._build_stats()
        self._build_analysis()
        self._build_actions()
        # podatci se učitavaju u on_show, kad su stvoreni svi ekrani aplikacije

    # izgled

    def _build_stats(self):
        """Kartice s brojem pacijenata, brojem zapisa i zadnjim uvezenim zapisom."""
        stats = ctk.CTkFrame(self, fg_color="transparent")
        stats.grid(row=2, column=0, padx=20, pady=(0, 10), sticky="ew")
        stats.grid_columnconfigure((0, 1, 2), weight=1, uniform="stats")

        self.patients_label, _ = self._add_card(stats, 0, "Pacijenti")
        self.records_label, _ = self._add_card(stats, 1, "EKG zapisi u bazi")
        self.latest_label, self.latest_note = self._add_card(stats, 2, "Zadnji uvezeni zapis", value_size=16)

    def _add_card(self, parent, column, caption, value_size=28):
        """Dodaje karticu i vraća (oznaka vrijednosti, oznaka napomene)."""
        card = ctk.CTkFrame(parent)
        card.grid(row=0, column=column, padx=(0 if column == 0 else 5, 0 if column == 2 else 5), sticky="nsew")
        ctk.CTkLabel(card, text=caption, text_color=MUTED_TEXT).pack(padx=15, pady=(10, 0), anchor="w")
        value = ctk.CTkLabel(card, text="—", font=ctk.CTkFont(size=value_size, weight="bold"), anchor="w")
        value.pack(padx=15, anchor="w", fill="x")
        note = ctk.CTkLabel(card, text="", text_color=MUTED_TEXT, font=ctk.CTkFont(size=11), anchor="w")
        note.pack(padx=15, pady=(0, 10), anchor="w", fill="x")
        return value, note

    def _build_analysis(self):
        """Kartica sa sažetkom zadnje analize u ovoj sesiji."""
        card = ctk.CTkFrame(self)
        card.grid(row=3, column=0, padx=20, pady=(0, 10), sticky="ew")
        card.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(card, text="Zadnja analiza", font=ctk.CTkFont(size=18, weight="bold")).grid(
            row=0, column=0, padx=15, pady=(12, 4), sticky="w"
        )
        self.analysis_title = ctk.CTkLabel(card, text="", font=ctk.CTkFont(size=15, weight="bold"), anchor="w")
        self.analysis_title.grid(row=1, column=0, padx=15, sticky="ew")
        self.analysis_details = ctk.CTkLabel(card, text="", anchor="w", justify="left")
        self.analysis_details.grid(row=2, column=0, padx=15, pady=(2, 12), sticky="ew")

    def _build_actions(self):
        """Gumbi za brzu navigaciju i osvježavanje te statusna poruka."""
        actions = ctk.CTkFrame(self, fg_color="transparent")
        actions.grid(row=4, column=0, padx=20, pady=(5, 0), sticky="ew")

        ctk.CTkButton(
            actions, text="👥 Pacijenti", height=40, command=lambda: self._go_to("patients")
        ).pack(side="left", padx=(0, 10))
        ctk.CTkButton(
            actions, text="📈 Analiza EKG-a", height=40, command=lambda: self._go_to("ecg_view")
        ).pack(side="left", padx=(0, 10))
        ctk.CTkButton(
            actions, text="Osvježi", width=90, height=40, fg_color="transparent", border_width=1,
            text_color=NORMAL_TEXT, command=self.refresh,
        ).pack(side="left")

        self.status_label = ctk.CTkLabel(self, text="", anchor="w", text_color=ERROR_TEXT, wraplength=800)
        self.status_label.grid(row=5, column=0, padx=20, pady=(10, 0), sticky="ew")

    # podatci

    def on_show(self):
        """Poziva ga glavni prozor pri prikazu ekrana."""
        self.refresh()

    def refresh(self):
        """Ponovno čita brojače iz baze i zadnju analizu."""
        try:
            n_patients = db_manager.count_patients()
            n_records = db_manager.count_ecg_records()
            latest = db_manager.get_latest_ecg_record()
        except sqlite3.Error as e:
            self.patients_label.configure(text="—")
            self.records_label.configure(text="—")
            self.latest_label.configure(text="—")
            self.latest_note.configure(text="")
            self.status_label.configure(text=f"Podatke iz baze nije moguće učitati: {e}")
        else:
            self.patients_label.configure(text=str(n_patients))
            self.records_label.configure(text=str(n_records))
            if latest is None:
                self.latest_label.configure(text="Nema zapisa")
                self.latest_note.configure(
                    text="Dodajte pacijenta i povežite EKG zapis." if n_patients == 0 else "Povežite EKG zapis s pacijentom."
                )
            else:
                self.latest_label.configure(text=Path(latest["file_path"]).name)
                self.latest_note.configure(
                    text=f"{latest['first_name']} {latest['last_name']}  ·  {_format_db_timestamp(latest['recording_date'])}"
                )
            self.status_label.configure(text="")

        self._show_analysis()

    def _show_analysis(self):
        analysis = self.get_last_analysis() if self.get_last_analysis else None
        if not analysis:
            self.analysis_title.configure(text="Još nema analize u ovoj sesiji.", text_color=MUTED_TEXT)
            self.analysis_details.configure(
                text="Otvorite ekran Analiza EKG-a i odaberite EKG datoteku ili zapis pacijenta."
            )
            return

        n_total = analysis["total_beats"]
        n_arrhythmic = analysis["arrhythmic_beats"]
        bpm = "—" if analysis["bpm"] is None else f"{analysis['bpm']:.1f} BPM"
        ratio = "—" if analysis["arrhythmia_ratio"] is None else f"{analysis['arrhythmia_ratio'] * 100:.2f} %"
        accuracy = "—" if analysis["accuracy"] is None else f"{analysis['accuracy'] * 100:.1f} %"

        self.analysis_title.configure(
            text=f"Zapis {analysis['record_name']}  ·  {analysis['patient_name'] or 'bez pacijenta'}",
            text_color=NORMAL_TEXT,
        )
        self.analysis_details.configure(
            text=(
                f"Prosječni BPM: {bpm}\n"
                f"Otkucaji: {n_total - n_arrhythmic} N  /  {n_arrhythmic} A  (udio aritmija: {ratio})\n"
                f"Točnost prema anotacijama: {accuracy}\n"
                f"Analizirano: {analysis['analyzed_at']:%d.%m.%Y. %H:%M:%S}"
            )
        )

    def _go_to(self, name):
        if self.navigate is not None:
            self.navigate(name)
