"""Upravljanje pacijentima i uvoz EKG zapisa."""

import sqlite3
from datetime import date, datetime
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

from database import db_manager

# vrijednosti moraju odgovarati CHECK ograničenju u database/schema.sql
GENDER_OPTIONS = ["M", "Ž", "Ostalo"]
DATE_FORMAT = "%Y-%m-%d"

SELECTED_COLOR = ("#3B8ED0", "#1F6AA5")
UNSELECTED_COLOR = "transparent"


class PatientsView(ctk.CTkFrame):
    """Ekran s formom za unos pacijenta, listom pacijenata i uvozom EKG-a."""

    def __init__(self, master, **kwargs):
        super().__init__(master, **kwargs)
        self.selected_patient_id = None
        self.selected_file = None
        self.patient_buttons = {}

        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(1, weight=1)

        title = ctk.CTkLabel(self, text="👥 Pacijenti", font=ctk.CTkFont(size=24, weight="bold"))
        title.grid(row=0, column=0, columnspan=2, padx=20, pady=(20, 10), sticky="w")

        self._build_form()
        self._build_right_side()
        self.refresh_patients()

    # izgled

    def _build_form(self):
        """Lijeva strana: forma za unos novog pacijenta."""
        form = ctk.CTkFrame(self)
        form.grid(row=1, column=0, padx=(20, 10), pady=(0, 20), sticky="nsew")
        form.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(form, text="Novi pacijent", font=ctk.CTkFont(size=18, weight="bold")).grid(
            row=0, column=0, padx=20, pady=(20, 15), sticky="w"
        )

        self.first_name_entry = self._add_entry(form, 1, "Ime", "npr. Ivan")
        self.last_name_entry = self._add_entry(form, 3, "Prezime", "npr. Horvat")
        self.dob_entry = self._add_entry(form, 5, "Datum rođenja", "GGGG-MM-DD")

        ctk.CTkLabel(form, text="Spol").grid(row=7, column=0, padx=20, pady=(10, 0), sticky="w")
        self.gender_menu = ctk.CTkOptionMenu(form, values=GENDER_OPTIONS)
        self.gender_menu.set(GENDER_OPTIONS[0])
        self.gender_menu.grid(row=8, column=0, padx=20, pady=(5, 0), sticky="ew")

        ctk.CTkButton(form, text="Spremi pacijenta", command=self.save_patient).grid(
            row=9, column=0, padx=20, pady=(25, 20), sticky="ew"
        )

    def _add_entry(self, parent, row, label, placeholder):
        """Dodaje natpis i polje za unos te vraća polje."""
        ctk.CTkLabel(parent, text=label).grid(row=row, column=0, padx=20, pady=(10, 0), sticky="w")
        entry = ctk.CTkEntry(parent, placeholder_text=placeholder, width=240)
        entry.grid(row=row + 1, column=0, padx=20, pady=(5, 0), sticky="ew")
        return entry

    def _build_right_side(self):
        """Desna strana: lista pacijenata i uvoz EKG zapisa."""
        right = ctk.CTkFrame(self, fg_color="transparent")
        right.grid(row=1, column=1, padx=(10, 20), pady=(0, 20), sticky="nsew")
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(right, text="Svi pacijenti", font=ctk.CTkFont(size=18, weight="bold")).grid(
            row=0, column=0, pady=(0, 10), sticky="w"
        )
        self.patient_list = ctk.CTkScrollableFrame(right)
        self.patient_list.grid(row=1, column=0, sticky="nsew")
        self.patient_list.grid_columnconfigure(0, weight=1)

        ecg_frame = ctk.CTkFrame(right)
        ecg_frame.grid(row=2, column=0, pady=(15, 0), sticky="ew")
        ecg_frame.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(ecg_frame, text="Uvoz EKG zapisa", font=ctk.CTkFont(size=18, weight="bold")).grid(
            row=0, column=0, columnspan=2, padx=20, pady=(15, 5), sticky="w"
        )
        self.selected_patient_label = ctk.CTkLabel(ecg_frame, text="Odabrani pacijent: —", anchor="w")
        self.selected_patient_label.grid(row=1, column=0, columnspan=2, padx=20, pady=(0, 5), sticky="ew")

        ctk.CTkButton(ecg_frame, text="Odaberi EKG datoteku (.dat)", command=self.choose_file).grid(
            row=2, column=0, padx=(20, 10), pady=5, sticky="w"
        )
        ctk.CTkButton(ecg_frame, text="Poveži s pacijentom", command=self.link_record).grid(
            row=2, column=1, padx=(10, 20), pady=5, sticky="e"
        )
        self.file_label = ctk.CTkLabel(ecg_frame, text="Datoteka nije odabrana.", anchor="w", wraplength=550)
        self.file_label.grid(row=3, column=0, columnspan=2, padx=20, pady=(5, 15), sticky="ew")

    # lista pacijenata

    def refresh_patients(self):
        """Ponovno učitava pacijente iz baze i iscrtava listu."""
        for widget in self.patient_list.winfo_children():
            widget.destroy()
        self.patient_buttons = {}

        try:
            patients = db_manager.get_all_patients()
        except sqlite3.Error as e:
            messagebox.showerror("Greška baze", f"Pacijente nije moguće učitati:\n{e}")
            return

        if not patients:
            ctk.CTkLabel(self.patient_list, text="U bazi još nema pacijenata.").grid(
                row=0, column=0, padx=10, pady=10, sticky="w"
            )
            self._select_patient(None, None)
            return

        for i, patient in enumerate(patients):
            text = (
                f"{patient['first_name']} {patient['last_name']}   |   "
                f"{patient['date_of_birth']}   |   {patient['gender'] or '—'}"
            )
            button = ctk.CTkButton(
                self.patient_list,
                text=text,
                anchor="w",
                fg_color=UNSELECTED_COLOR,
                text_color=("gray10", "gray90"),
                hover_color=("gray80", "gray30"),
                command=lambda p=patient: self._select_patient(p["id"], f"{p['first_name']} {p['last_name']}"),
            )
            button.grid(row=i, column=0, padx=5, pady=2, sticky="ew")
            self.patient_buttons[patient["id"]] = (button, f"{patient['first_name']} {patient['last_name']}")

        # zadrži odabir nakon osvježavanja ako pacijent još postoji
        if self.selected_patient_id in self.patient_buttons:
            _, name = self.patient_buttons[self.selected_patient_id]
            self._select_patient(self.selected_patient_id, name)
        else:
            self._select_patient(None, None)

    def _select_patient(self, patient_id, name):
        """Označava odabranog pacijenta u listi."""
        self.selected_patient_id = patient_id
        for pid, (button, _) in self.patient_buttons.items():
            button.configure(fg_color=SELECTED_COLOR if pid == patient_id else UNSELECTED_COLOR)
        self.selected_patient_label.configure(text=f"Odabrani pacijent: {name or '—'}")

    # akcije

    def save_patient(self):
        """Validira formu i sprema novog pacijenta u bazu."""
        first_name = self.first_name_entry.get().strip()
        last_name = self.last_name_entry.get().strip()
        dob = self.dob_entry.get().strip()
        gender = self.gender_menu.get()

        missing = [
            label
            for label, value in (("Ime", first_name), ("Prezime", last_name), ("Datum rođenja", dob))
            if not value
        ]
        if missing:
            messagebox.showerror("Nedostaju podatci", "Obavezna polja nisu popunjena:\n• " + "\n• ".join(missing))
            return

        try:
            dob_date = datetime.strptime(dob, DATE_FORMAT).date()
        except ValueError:
            messagebox.showerror("Neispravan datum", "Datum rođenja mora biti u obliku GGGG-MM-DD (npr. 1985-05-12).")
            return
        if dob_date > date.today():
            messagebox.showerror("Neispravan datum", "Datum rođenja ne može biti u budućnosti.")
            return

        try:
            patient_id = db_manager.add_patient(first_name, last_name, dob_date.strftime(DATE_FORMAT), gender)
        except sqlite3.Error as e:
            messagebox.showerror("Greška baze", f"Pacijenta nije moguće spremiti:\n{e}")
            return

        for entry in (self.first_name_entry, self.last_name_entry, self.dob_entry):
            entry.delete(0, "end")
        self.gender_menu.set(GENDER_OPTIONS[0])

        self.selected_patient_id = patient_id
        self.refresh_patients()
        messagebox.showinfo("Spremljeno", f"Pacijent {first_name} {last_name} spremljen je.")

    def choose_file(self):
        """Otvara dijalog za odabir PhysioNet EKG datoteke."""
        file_path = filedialog.askopenfilename(
            title="Odaberi EKG zapis",
            filetypes=[("PhysioNet EKG", "*.dat *.hea")],
        )
        if not file_path:
            return
        self.selected_file = Path(file_path)
        self.file_label.configure(text=f"Odabrana datoteka: {self.selected_file}")

    def link_record(self):
        """Sprema odabranu EKG datoteku kao zapis odabranog pacijenta."""
        if self.selected_patient_id is None:
            messagebox.showwarning("Nema pacijenta", "Najprije odaberite pacijenta iz liste.")
            return
        if self.selected_file is None:
            messagebox.showwarning("Nema datoteke", "Najprije odaberite EKG datoteku.")
            return
        if not self.selected_file.is_file():
            messagebox.showerror("Datoteka ne postoji", f"Datoteka više ne postoji:\n{self.selected_file}")
            return
        # wfdb za učitavanje zapisa treba i .hea i .dat datoteku
        for suffix in (".hea", ".dat"):
            companion = self.selected_file.with_suffix(suffix)
            if not companion.is_file():
                messagebox.showerror(
                    "Nepotpun zapis", f"Uz odabrani zapis nedostaje datoteka:\n{companion}"
                )
                return

        try:
            db_manager.add_ecg_record(self.selected_patient_id, self.selected_file)
        except sqlite3.Error as e:
            messagebox.showerror("Greška baze", f"EKG zapis nije moguće spremiti:\n{e}")
            return

        _, name = self.patient_buttons.get(self.selected_patient_id, (None, "pacijent"))
        messagebox.showinfo("Zapis povezan", f"EKG zapis '{self.selected_file.name}' povezan je s: {name}.")
        self.selected_file = None
        self.file_label.configure(text="Datoteka nije odabrana.")
