"""Ulazna točka aplikacije CardioVision."""

import sqlite3
import sys
from tkinter import messagebox

from database import db_manager
from gui.app import CardioVisionApp


def main():
    try:
        db_manager.init_db()
    except (sqlite3.Error, OSError) as e:
        messagebox.showerror("CardioVision", f"Bazu podataka nije moguće inicijalizirati:\n{e}")
        sys.exit(1)

    app = CardioVisionApp()
    app.mainloop()


if __name__ == "__main__":
    main()
