# Doble click para abrir Naxa Aim Sensi Detector (necesita Python 3 instalado).
import os, sys, subprocess, runpy

AQUI = os.path.dirname(os.path.abspath(__file__))
PROG = os.path.join(AQUI, "programa")


def aviso(titulo, texto):
    try:
        import tkinter as tk
        from tkinter import messagebox
        r = tk.Tk(); r.withdraw()
        messagebox.showinfo(titulo, texto)
        r.destroy()
    except Exception:
        pass


try:
    import cramjam  # noqa: F401
except ImportError:
    aviso("Naxa Aim Sensi Detector",
          "Primera vez: voy a instalar un componente pequeño (cramjam).\n"
          "Tarda unos segundos. Pulsa Aceptar y espera.")
    flags = 0x08000000 if os.name == "nt" else 0  # sin ventana negra
    py = sys.executable.replace("pythonw.exe", "python.exe")
    res = subprocess.run([py, "-m", "pip", "install", "--disable-pip-version-check", "--quiet", "cramjam"],
                         creationflags=flags)
    if res.returncode != 0:
        aviso("Naxa Aim Sensi Detector",
              "No pude instalar cramjam. Revisa tu conexión a internet y vuelve a intentarlo.\n"
              "(Solo hace falta para leer open-aim; KovaaK's funciona igual.)")

sys.path.insert(0, PROG)
os.chdir(PROG)
sys.argv = [os.path.join(PROG, "senscoach.py")]
runpy.run_path(sys.argv[0], run_name="__main__")
