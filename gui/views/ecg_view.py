"""Vizualizacija EKG signala (privremeni prikaz)."""

import customtkinter as ctk


class ECGView(ctk.CTkFrame):
    """Ekran za prikaz i analizu EKG zapisa."""

    def __init__(self, master, **kwargs):
        super().__init__(master, **kwargs)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        title = ctk.CTkLabel(self, text="📈 Analiza EKG-a", font=ctk.CTkFont(size=24, weight="bold"))
        title.grid(row=0, column=0, padx=30, pady=(30, 10), sticky="w")

        placeholder = ctk.CTkLabel(self, text="Vizualizacija EKG-a - u izradi", font=ctk.CTkFont(size=16))
        placeholder.grid(row=1, column=0, padx=30, pady=30)
