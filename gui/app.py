"""Glavni prozor aplikacije i navigacija između ekrana."""

import customtkinter as ctk

from gui.views.dashboard import DashboardView
from gui.views.ecg_view import ECGView
from gui.views.patients import PatientsView

APPEARANCE_MODES = ["System", "Dark", "Light"]
ACTIVE_COLOR = ("gray75", "gray25")


class CardioVisionApp(ctk.CTk):
    """Glavni prozor s bočnom trakom i izmjenjivim ekranima."""

    def __init__(self):
        ctk.set_appearance_mode("System")
        ctk.set_default_color_theme("blue")
        super().__init__()

        self.title("CardioVision – analiza EKG-a")
        self.geometry("1100x700")
        self.minsize(900, 600)

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self._build_sidebar()

        # svi se ekrani stvaraju jednom, a prikazuje se samo aktivni
        self.views = {
            "dashboard": DashboardView(
                self,
                navigate=self.show_view,
                # lambda se izvršava tek pri prikazu, kad ecg_view već postoji
                get_last_analysis=lambda: self.views["ecg_view"].last_analysis,
                corner_radius=0,
                fg_color="transparent",
            ),
            "patients": PatientsView(self, corner_radius=0, fg_color="transparent"),
            "ecg_view": ECGView(self, corner_radius=0, fg_color="transparent"),
        }
        self.current_view = None
        self.show_view("dashboard")

    def _build_sidebar(self):
        """Lijeva bočna traka s navigacijom i odabirom teme."""
        sidebar = ctk.CTkFrame(self, width=200, corner_radius=0)
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_rowconfigure(4, weight=1)

        ctk.CTkLabel(sidebar, text="❤ CardioVision", font=ctk.CTkFont(size=20, weight="bold")).grid(
            row=0, column=0, padx=20, pady=(25, 20)
        )

        self.nav_buttons = {}
        nav_items = [
            ("dashboard", "📊 Dashboard"),
            ("patients", "👥 Pacijenti"),
            ("ecg_view", "📈 Analiza EKG-a"),
        ]
        for row, (name, text) in enumerate(nav_items, start=1):
            button = ctk.CTkButton(
                sidebar,
                text=text,
                anchor="w",
                height=40,
                corner_radius=0,
                fg_color="transparent",
                text_color=("gray10", "gray90"),
                hover_color=("gray70", "gray30"),
                command=lambda n=name: self.show_view(n),
            )
            button.grid(row=row, column=0, sticky="ew")
            self.nav_buttons[name] = button

        ctk.CTkLabel(sidebar, text="Tema:", anchor="w").grid(row=5, column=0, padx=20, pady=(10, 0), sticky="w")
        theme_menu = ctk.CTkOptionMenu(sidebar, values=APPEARANCE_MODES, command=ctk.set_appearance_mode)
        theme_menu.set("System")
        theme_menu.grid(row=6, column=0, padx=20, pady=(5, 20), sticky="ew")

    def show_view(self, name):
        """Skriva trenutni ekran, prikazuje odabrani i ističe njegov gumb."""
        if name == self.current_view:
            return
        if self.current_view is not None:
            self.views[self.current_view].grid_forget()
        self.views[name].grid(row=0, column=1, sticky="nsew")
        self.current_view = name
        # ekrani koji ovise o bazi osvježavaju se pri svakom prikazu
        on_show = getattr(self.views[name], "on_show", None)
        if on_show is not None:
            on_show()

        for view_name, button in self.nav_buttons.items():
            button.configure(fg_color=ACTIVE_COLOR if view_name == name else "transparent")
