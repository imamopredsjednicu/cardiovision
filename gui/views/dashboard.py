"""Nadzorna ploča (privremeni prikaz)."""

import customtkinter as ctk


class DashboardView(ctk.CTkFrame):
    """Početni ekran aplikacije."""

    def __init__(self, master, **kwargs):
        super().__init__(master, **kwargs)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        title = ctk.CTkLabel(self, text="📊 Dashboard", font=ctk.CTkFont(size=24, weight="bold"))
        title.grid(row=0, column=0, padx=30, pady=(30, 10), sticky="w")

        placeholder = ctk.CTkLabel(self, text="Nadzorna ploča - u izradi", font=ctk.CTkFont(size=16))
        placeholder.grid(row=1, column=0, padx=30, pady=30)
