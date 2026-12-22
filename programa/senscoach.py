#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Naxa Aim Sensi Detector (NASD)  -  encuentra tu sensibilidad ideal de VALORANT con open-aim o KovaaK's (gratis).

* open-aim: lee (solo lectura) %APPDATA%\\AimTrainer. open-aim no guarda la sens de cada
  partida, asi que NASD la anota en vivo mientras juegas.
* KovaaK's: lee (solo lectura) la carpeta stats. Cada partida ya trae su sensibilidad.
* Metodo PSA guiado: en cada ronda comparas dos sensibilidades (A-B-B-A), se queda la mejor
  y la otra se acerca. Nunca modifica los juegos.
"""
import csv
import json
import math
import os
import sys
from datetime import datetime

import tkinter as tk
from tkinter import ttk, filedialog

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import core  # noqa: E402
from core import (METRICS, SOURCES, PATTERN, Coach, OpenAimSource, KovaaksSource,  # noqa: E402
                  cm360, fmt, compare, pct, peak_of_curve, result_notes, history_analysis,
                  BANDS, sens_band, band_position, scenario_noise, stability, sens_report)

CONFIG_PATH = os.path.join(HERE, "config.json")
RESULTS_DIR = os.path.join(HERE, "resultados")
POLL_MS = 1500

BG = "#0a0c14"
HEAD = "#0e1120"
PANEL = "#131729"
PANEL2 = "#1a1f36"
LINE = "#272d4a"
TEXT = "#f4eee6"
DIM = "#9aa1bf"
RED = "#ff6b4f"        # coral Naxa: acento principal
RED_HI = "#ff8a73"
GREEN = "#4fe0a0"
YELLOW = "#ffc95c"
BLUE = "#6b83ff"       # azul Naxa aclarado para fondo oscuro
NAXA_BLUE = "#2d4cff"
CREAM = "#fff6ec"
FONT = "Segoe UI"
NUM = "Bahnschrift"    # numeros tipo HUD (viene con Windows)
BAND_COLORS = {"baja": BLUE, "media": GREEN, "alta": RED}
APP_NAME = "Naxa Aim Sensi Detector"
SENS_COLORS = ["#5aa9ff", "#4fe08c", "#ffd24f", "#c084fc", "#ff8a4c", "#ff4655", "#2dd4bf", "#f472b6"]


def state_path(src):
    return os.path.join(HERE, f"sesion_{src}.json")


def load_json(p):
    try:
        with open(p, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def save_json(p, d):
    try:
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(d, fh, indent=2, ensure_ascii=False)
    except Exception:
        pass


def beep(kind="ok"):
    try:
        import winsound
        if kind == "ok":
            winsound.Beep(880, 120)
        elif kind == "change":
            winsound.Beep(660, 120)
            winsound.Beep(990, 160)
        else:
            winsound.Beep(300, 250)
    except Exception:
        pass


def metric_text(key, v):
    if v is None:
        return "—"
    if key == "score":
        return f"{v:,.0f}".replace(",", ".")
    if key in ("first", "accuracy", "over_oa"):
        return f"{v:.0f}%"
    if key == "ttk":
        return f"{v:.0f} ms"
    if key == "over_k":
        return f"{v:.1f}"
    return f"{v:.2f}"


def save_results(c, peak):
    os.makedirs(RESULTS_DIR, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M")
    base = os.path.join(RESULTS_DIR, f"sesion_{c.source}_{stamp}")
    data = {"fecha": stamp, "fuente": SOURCES[c.source]["name"], "escenario": c.name, "dpi": c.dpi,
            "sens_inicial": c.s0, "recomendada": c.final, "edpi": c.final * c.dpi,
            "cm360": cm360(c.final, c.dpi), "pico_curva": peak, "rondas": c.rounds_log,
            "partidas": c.runs, "resumen": c.summary()}
    with open(base + ".json", "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
    with open(base + ".csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["ronda", "orden", "sens", "cm360", "puntuacion", "precision", "primer_disparo",
                    "overflick_u_overshots", "tiempo_kill_ms", "kills", "fecha"])
        for r in c.runs:
            w.writerow([r["round"] + 1, r["slot"], r["sens"], f"{cm360(r['sens'], c.dpi):.1f}", r.get("score"),
                        r.get("accuracy"), r.get("first"), r.get("over"), r.get("ttk"), r.get("kills"),
                        datetime.fromtimestamp((r.get("createdAt") or 0) / 1000).strftime("%Y-%m-%d %H:%M:%S")])
    return base + ".csv"


# ---------------------------------------------------------------------------
class App:
    def __init__(self, root):
        self.root = root
        root.title(f"{APP_NAME} · NASD")
        root.configure(bg=BG)
        root.geometry("1120x820")
        root.minsize(940, 700)
        self.cfg = load_json(CONFIG_PATH) or {}
        self.sources = {
            "openaim": OpenAimSource(self.cfg.get("openaim_dir")),
            "kovaaks": KovaaksSource(self.cfg.get("kovaaks_dir")),
        }
        self.coaches = {}
        self.results = {}       # src -> (coach, peak, path) recien terminado
        self.events = {}        # src -> (msg, color)
        for s in SOURCES:
            st = load_json(state_path(s))
            if st and st.get("active") and not st.get("done"):
                self.coaches[s] = Coach.from_dict(st)
                self.events[s] = ("Sesión recuperada." + (
                    " Las partidas de open-aim jugadas con NASD cerrado no cuentan."
                    if s == "openaim" else " Las partidas que jugaste mientras estaba cerrado ya cuentan."),
                    YELLOW)
        for src in self.sources.values():
            src.poll()          # primera lectura: marca lo existente como visto
        # KovaaK's: recuperar partidas jugadas con el programa cerrado
        kc = self.coaches.get("kovaaks")
        if kc:
            for r in self.sources["kovaaks"].all_runs():
                self._feed("kovaaks", r, sound=False)
        default_src = self.cfg.get("source")
        if default_src not in SOURCES:
            default_src = "kovaaks" if self.sources["kovaaks"].exists() else "openaim"
        self.src = default_src
        self.tab = "test"
        self.topmost = tk.BooleanVar(value=bool(self.cfg.get("topmost", False)))
        root.attributes("-topmost", self.topmost.get())
        self._style()
        self._build_shell()
        self.render()
        root.after(POLL_MS, self.poll)

    # ------------------------------------------------------------------ estilo
    def _style(self):
        st = ttk.Style()
        try:
            st.theme_use("clam")
        except tk.TclError:
            pass
        st.configure("TCombobox", fieldbackground=PANEL2, background=PANEL2, foreground=TEXT,
                     arrowcolor=TEXT, bordercolor=LINE, lightcolor=PANEL2, darkcolor=PANEL2)
        st.map("TCombobox", fieldbackground=[("readonly", PANEL2)], foreground=[("readonly", TEXT)],
               selectbackground=[("readonly", PANEL2)], selectforeground=[("readonly", TEXT)])
        self.root.option_add("*TCombobox*Listbox.background", PANEL2)
        self.root.option_add("*TCombobox*Listbox.foreground", TEXT)
        self.root.option_add("*TCombobox*Listbox.selectBackground", RED)
        self.root.option_add("*TCombobox*Listbox.font", (FONT, 10))
        st.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=TEXT, rowheight=26,
                     font=(NUM, 10), borderwidth=0, bordercolor=PANEL, lightcolor=PANEL, darkcolor=PANEL)
        st.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        st.configure("Treeview.Heading", background=PANEL2, foreground=DIM, font=(FONT, 9, "bold"),
                     borderwidth=0, relief="flat", bordercolor=PANEL2, lightcolor=PANEL2, darkcolor=PANEL2)
        st.map("Treeview", background=[("selected", LINE)])
        st.map("Treeview.Heading", background=[("active", LINE)])
        st.configure("Vertical.TScrollbar", background=PANEL2, troughcolor=BG, bordercolor=BG,
                     arrowcolor=DIM, lightcolor=PANEL2, darkcolor=PANEL2, gripcount=0, arrowsize=12)
        st.map("Vertical.TScrollbar", background=[("active", LINE), ("!active", PANEL2)],
               arrowcolor=[("active", TEXT)])

    # ------------------------------------------------------------- utilidades
    def L(self, parent, text, size=10, color=TEXT, bold=False, bg=None, wrap=None, **kw):
        bg = bg if bg is not None else parent.cget("bg")
        lb = tk.Label(parent, text=text, bg=bg, fg=color, font=(FONT, size, "bold" if bold else "normal"),
                      justify=kw.pop("justify", "left"), **kw)
        if wrap:
            lb.config(wraplength=wrap)
        return lb

    def B(self, parent, text, cmd, kind="primary", size=10):
        colors = {"primary": (RED, RED_HI, "#1a0a06"), "ghost": (PANEL2, LINE, TEXT),
                  "tab": (HEAD, PANEL, DIM), "tab_on": (HEAD, HEAD, TEXT)}
        bg, abg, fg = colors[kind]
        return tk.Button(parent, text=text, command=cmd, bg=bg, fg=fg, activebackground=abg,
                         activeforeground=fg if kind != "tab" else TEXT, relief="flat", bd=0,
                         font=(FONT, size, "bold"), padx=14, pady=7, cursor="hand2", highlightthickness=0)

    def card(self, parent, title=None, sub=None, pad=14):
        f = tk.Frame(parent, bg=PANEL, highlightthickness=1, highlightbackground=LINE)
        inner = tk.Frame(f, bg=PANEL)
        inner.pack(fill="both", expand=True, padx=pad, pady=pad - 2)
        if title:
            self.L(inner, title, 11, TEXT, True).pack(anchor="w")
        if sub:
            self.L(inner, sub, 9, DIM, wrap=440).pack(anchor="w", pady=(1, 6))
        return f, inner

    def E(self, parent, value, width=10):
        e = tk.Entry(parent, bg=PANEL2, fg=TEXT, insertbackground=TEXT, relief="flat", font=(FONT, 13),
                     width=width, highlightthickness=1, highlightbackground=LINE, highlightcolor=RED)
        e.insert(0, str(value))
        return e

    def clear(self, frame):
        for w in frame.winfo_children():
            w.destroy()

    # ---------------------------------------------------------------- marco
    def _build_shell(self):
        head = tk.Frame(self.root, bg=HEAD)
        head.pack(fill="x")
        left = tk.Frame(head, bg=HEAD)
        left.pack(side="left", padx=20, pady=14)
        logo = tk.Canvas(left, width=44, height=44, bg=HEAD, highlightthickness=0)
        logo.pack(side="left", padx=(0, 12))
        self._logo(logo, 44)
        t = tk.Frame(left, bg=HEAD)
        t.pack(side="left")
        tt = tk.Frame(t, bg=HEAD)
        tt.pack(anchor="w")
        self.L(tt, "Naxa Aim ", 17, TEXT, True).pack(side="left")
        self.L(tt, "Sensi Detector", 17, RED, True).pack(side="left")
        self.L(t, "NASD  ·  tu sensibilidad ideal de VALORANT, medida jugando", 9, DIM).pack(anchor="w")

        mid = tk.Frame(head, bg=HEAD)
        mid.pack(side="left", padx=34)
        pills = tk.Frame(mid, bg=PANEL2, highlightthickness=1, highlightbackground=LINE)
        pills.pack(anchor="w")
        self.pill = {}
        for key in ("kovaaks", "openaim"):
            b = tk.Button(pills, text=SOURCES[key]["name"], command=lambda k=key: self.switch(k),
                          relief="flat", bd=0, font=(FONT, 10, "bold"), padx=20, pady=7, cursor="hand2",
                          highlightthickness=0)
            b.pack(side="left", padx=3, pady=3)
            self.pill[key] = b

        right = tk.Frame(head, bg=HEAD)
        right.pack(side="right", padx=20)
        tk.Checkbutton(right, text="Siempre visible", variable=self.topmost, command=self.toggle_top,
                       bg=HEAD, fg=DIM, selectcolor=PANEL2, activebackground=HEAD, activeforeground=TEXT,
                       font=(FONT, 9), highlightthickness=0, bd=0).pack(anchor="e")

        tk.Frame(self.root, bg=LINE, height=1).pack(fill="x")
        self.statusbar = tk.Frame(self.root, bg=BG)
        self.statusbar.pack(fill="x", padx=20, pady=(12, 0))
        self.status_dot = tk.Canvas(self.statusbar, width=10, height=10, bg=BG, highlightthickness=0)
        self.status_dot.pack(side="left", padx=(0, 8))
        self.status = self.L(self.statusbar, "", 10, DIM, bg=BG)
        self.status.pack(side="left")
        self.folder_btn = self.B(self.statusbar, "Cambiar carpeta", self.pick_folder, "ghost", 9)

        tabs = tk.Frame(self.root, bg=BG)
        tabs.pack(fill="x", padx=20, pady=(10, 0))
        self.tabbtn = {}
        self.tabline = {}
        for key, name in (("test", "Prueba guiada"), ("hist", "Historial"), ("help", "Qué significa cada dato")):
            cell = tk.Frame(tabs, bg=BG)
            cell.pack(side="left", padx=(0, 6))
            b = tk.Button(cell, text=name, command=lambda k=key: self.set_tab(k), relief="flat", bd=0,
                          font=(FONT, 10, "bold"), padx=12, pady=8, cursor="hand2", highlightthickness=0)
            b.pack()
            ln = tk.Frame(cell, height=3, bg=BG)
            ln.pack(fill="x", padx=8)
            self.tabbtn[key] = b
            self.tabline[key] = ln
        tk.Frame(self.root, bg=LINE, height=1).pack(fill="x", padx=20)
        wrap = tk.Frame(self.root, bg=BG)
        wrap.pack(fill="both", expand=True, padx=(20, 4), pady=(14, 8))
        self.canvas = tk.Canvas(wrap, bg=BG, highlightthickness=0)
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.content = tk.Frame(self.canvas, bg=BG)
        win = self.canvas.create_window((0, 0), window=self.content, anchor="nw")
        self.content.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(win, width=e.width - 12))
        self.root.bind_all("<MouseWheel>", self._wheel)
        self.root.bind_all("<Button-4>", lambda e: self.canvas.yview_scroll(-2, "units"))
        self.root.bind_all("<Button-5>", lambda e: self.canvas.yview_scroll(2, "units"))

    @staticmethod
    def _logo(cv, s):
        """Logo Naxa: 'n' crema con punto coral sobre azul, esquinas redondeadas."""
        r = s * 0.24
        pts = [r, 0, s - r, 0, s, 0, s, r, s, s - r, s, s, s - r, s, r, s, 0, s, 0, s - r, 0, r, 0, 0]
        cv.create_polygon(pts, smooth=True, fill=NAXA_BLUE, outline="")
        cv.create_text(s * 0.44, s * 0.47, text="n", fill=CREAM, font=(NUM, int(s * 0.5), "bold"))
        d = s * 0.11
        cx, cy = s * 0.74, s * 0.66
        cv.create_oval(cx - d, cy - d, cx + d, cy + d, fill=RED, outline="")

    def gauge(self, parent, sens, dpi, bg=PANEL, width=460, marks=None):
        """Medidor baja / media / alta con la sens marcada (por eDPI)."""
        h = 62
        cv = tk.Canvas(parent, height=h, bg=bg, highlightthickness=0, width=width)
        top = 600.0
        pad = 8

        def draw(_=None):
            cv.delete("all")
            w = max(cv.winfo_width(), 200)
            X = lambda e: pad + (w - 2 * pad) * min(e, top) / top
            lo = 0
            y0, y1 = 26, 34
            for hi, key, name, _ in BANDS:
                hi2 = min(hi, top)
                on = sens_band(sens, dpi)["key"] == key
                col = BAND_COLORS[key] if on else LINE
                cv.create_rectangle(X(lo) + (2 if lo else 0), y0, X(hi2) - (2 if hi2 < top else 0), y1,
                                    fill=col, width=0)
                cv.create_text((X(lo) + X(hi2)) / 2, y1 + 15, text=name.replace("Sens ", ""),
                               fill=TEXT if on else DIM, font=(FONT, 9, "bold" if on else "normal"))
                lo = hi2
            for e in (200, 400):
                cv.create_text(X(e), y0 - 9, text=str(e), fill=DIM, font=(NUM, 8))
            for s2, col in (marks or []):
                x = X(s2 * dpi)
                cv.create_rectangle(x - 2, y0 - 5, x + 2, y1 + 5, fill=col, outline=bg)
            x = X(sens * dpi)
            cv.create_polygon(x - 7, 4, x + 7, 4, x, 14, fill=CREAM, outline="")
            cv.create_line(x, 14, x, y1 + 3, fill=CREAM, width=2)
        cv.bind("<Configure>", draw)
        return cv

    def _wheel(self, e):
        if self.content.winfo_height() > self.canvas.winfo_height():
            self.canvas.yview_scroll(int(-e.delta / 120) * 2, "units")

    def toggle_top(self):
        self.root.attributes("-topmost", self.topmost.get())
        self.cfg["topmost"] = self.topmost.get()
        save_json(CONFIG_PATH, self.cfg)

    def switch(self, key):
        self.src = key
        self.cfg["source"] = key
        save_json(CONFIG_PATH, self.cfg)
        self.render()

    def set_tab(self, key):
        self.tab = key
        self.render()

    def pick_folder(self):
        d = filedialog.askdirectory(title="Elige la carpeta 'stats' de KovaaK's")
        if d:
            self.cfg["kovaaks_dir"] = d
            save_json(CONFIG_PATH, self.cfg)
            self.sources["kovaaks"] = KovaaksSource(d)
            self.sources["kovaaks"].poll()
            self.render()

    def refresh_header(self):
        for k, b in self.pill.items():
            on = k == self.src
            active = k in self.coaches and not self.coaches[k].done
            b.config(bg=RED if on else PANEL2, fg="#1a0a06" if on else DIM,
                     activebackground=RED_HI if on else LINE, activeforeground="#1a0a06" if on else TEXT,
                     text=SOURCES[k]["name"] + ("  · en curso" if active else ""))
        for k, b in self.tabbtn.items():
            on = k == self.tab
            b.config(bg=BG, fg=TEXT if on else DIM, activebackground=BG, activeforeground=TEXT)
            self.tabline[k].config(bg=RED if on else BG)
        src = self.sources[self.src]
        if self.src == "kovaaks":
            self.folder_btn.pack(side="left", padx=10)
        else:
            self.folder_btn.pack_forget()
        if src.error:
            col = RED
            self.status.config(text=src.error + (
                "  Usa 'Cambiar carpeta' y elige la carpeta stats." if self.src == "kovaaks" else ""), fg=RED)
        elif self.src == "openaim":
            col = GREEN
            self.status.config(text=f"open-aim conectado  ·  sensibilidad actual {fmt(src.sens or 0.5)}  ·  "
                                    f"{len(src.runs)} partidas guardadas", fg=TEXT)
        else:
            col = GREEN
            n = len(src.cache)
            s = src.sens
            self.status.config(text=f"KovaaK's conectado  ·  {n} partidas  ·  última con sens "
                                    f"{fmt(s) if s else '?'} a {src.dpi or '?'} DPI", fg=TEXT)
        self.status_dot.delete("all")
        self.status_dot.create_oval(1, 1, 9, 9, fill=col, outline="")

    # -------------------------------------------------------------- render
    def render(self):
        self.refresh_header()
        self.clear(self.content)
        self.canvas.yview_moveto(0)
        self.live = {}
        if self.tab == "help":
            self.view_help()
        elif self.tab == "hist":
            self.view_history()
        else:
            c = self.coaches.get(self.src)
            if self.src in self.results:
                self.view_results()
            elif c and c.active and not c.done:
                self.view_coach()
            else:
                self.view_setup()

    # ------------------------------------------------------------- polling
    def poll(self):
        try:
            self.poll_once()
        finally:
            self.root.after(POLL_MS, self.poll)

    def _feed(self, key, run, sound=True):
        c = self.coaches.get(key)
        if not c or not c.active or c.done:
            return None
        kind, msg = c.on_run(run)
        if kind == "ignored":
            return None
        self.events[key] = (msg, GREEN if kind in ("ok", "round", "done") else YELLOW)
        save_json(state_path(key), c.to_dict())
        if kind == "done":
            peak = getattr(c, "peak", None)
            try:
                path = save_results(c, peak)
            except Exception as ex:
                path = f"(no se pudo guardar: {ex})"
            self.results[key] = (c, peak, path)
            try:
                os.remove(state_path(key))
            except OSError:
                pass
            self.coaches.pop(key, None)
        if sound:
            beep("change" if kind in ("round", "done") or (kind == "ok" and PATTERN[c.idx] != PATTERN[c.idx - 1])
                 else "ok" if kind == "ok" else "bad")
        return kind

    def poll_once(self):
        changed = False
        for key, src in self.sources.items():
            for run in src.poll():
                k = self._feed(key, run)
                if k:
                    changed = True
                    if k == "done" and key == self.src:
                        self.tab = "test"
        if changed:
            self.render()
        else:
            self.refresh_header()
            if self.live:
                self.update_coach()

    # ================================================================ VISTAS
    # ---------------------------------------------------------- configuracion
    def view_setup(self):
        src = self.sources[self.src]
        name = SOURCES[self.src]["name"]
        cols = tk.Frame(self.content, bg=BG)
        cols.pack(fill="both", expand=True)
        cols.columnconfigure(0, weight=5, uniform="c")
        cols.columnconfigure(1, weight=4, uniform="c")

        f, b = self.card(cols, f"Nueva prueba en {name}",
                         "Elige con qué empezar. Todo se puede dejar como viene.")
        f.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        form = tk.Frame(b, bg=PANEL)
        form.pack(fill="x", pady=(6, 0))
        dpi0 = self.cfg.get("dpi") or (self.sources["kovaaks"].dpi if self.sources["kovaaks"].exists() else None) or 800
        s_now = src.sens if src.sens else self.cfg.get("sens", 0.5)
        fields = [("DPI de tu mouse", dpi0, "El DPI con el que juegas VALORANT. Solo se usa para calcular cm/360 y eDPI."),
                  ("Sensibilidad para empezar", fmt(s_now), "La prueba arranca comparando la mitad y 1,5 veces este valor."),
                  ("Rondas", self.cfg.get("rounds", 5), "Cada ronda son 4 partidas. 5 rondas suelen bastar; más = más exacto.")]
        self.inp = []
        for i, (lab, val, hint) in enumerate(fields):
            self.L(form, lab, 9, DIM, True).grid(row=i * 2, column=0, sticky="w", pady=(6, 0))
            e = self.E(form, val, 10)
            e.grid(row=i * 2 + 1, column=0, sticky="w")
            self.L(form, hint, 9, DIM, wrap=300).grid(row=i * 2 + 1, column=1, sticky="w", padx=12)
            self.inp.append(e)
        self.L(b, "Escenario de la prueba", 9, DIM, True).pack(anchor="w", pady=(12, 2))
        # Estabilidad: cuanto varian tus puntos en cada escenario. Los estables van primero.
        hist = src.history()
        noise = {}
        for sid, _, _, _ in src.scenarios():
            noise[sid] = scenario_noise([r for r in hist if r["sid"] == sid])
        order = {"stable": 0, "ok": 1, "nodata": 2, "bad": 3}
        self.scen = sorted(src.scenarios(), key=lambda x: (order[stability(noise[x[0]])[0]],
                                                          noise[x[0]] if noise[x[0]] is not None else 0, -x[2]))
        self.scen_noise = noise
        tag = {"stable": "ESTABLE", "ok": "aceptable", "nodata": "sin datos", "bad": "inestable"}
        self.cb = ttk.Combobox(b, state="readonly", font=(FONT, 10))
        self.cb["values"] = [f"{n}   ·   {tag[stability(noise[sid])[0]]}   ·   {k} partidas"
                             for sid, n, k, _ in self.scen]
        prev = self.cfg.get(f"scenario_{self.src}")
        idx = next((i for i, s in enumerate(self.scen) if s[0] == prev), 0)
        if self.scen:
            self.cb.current(idx)
        self.cb.pack(fill="x")
        self.stab = self.L(b, "", 9, DIM, wrap=470)
        self.stab.pack(anchor="w", pady=(6, 0))

        def show_stab(_=None):
            if not self.scen or self.cb.current() < 0:
                return
            k, _, why = stability(noise[self.scen[self.cb.current()][0]])
            self.stab.config(text=why, fg={"stable": GREEN, "ok": YELLOW, "bad": RED}.get(k, DIM))
        self.cb.bind("<<ComboboxSelected>>", show_stab)
        show_stab()
        good = [n for sid, n, _, _ in self.scen if stability(noise[sid])[0] == "stable"][:3]
        rec = ("Usa siempre el mismo escenario durante la prueba. Los de arriba son en los que tus puntos varían "
               "menos, así la sensibilidad pesa más que la suerte"
               + (f" (te recomiendo: {', '.join(good)})." if good else
                  ". Aún no tienes ninguno estable: juega 5 partidas seguidas de un escenario de tiempo fijo "
                  "(tracking o clicking) y pulsa Actualizar."))
        self.L(b, rec, 9, DIM, wrap=470).pack(anchor="w", pady=(6, 0))
        row = tk.Frame(b, bg=PANEL)
        row.pack(fill="x", pady=(14, 0))
        self.B(row, "Empezar prueba", self.start_session).pack(side="left")
        self.B(row, "Actualizar", self.render, "ghost").pack(side="left", padx=8)
        self.err = self.L(b, "", 9, RED)
        self.err.pack(anchor="w", pady=(6, 0))

        f2, b2 = self.card(cols, "Cómo funciona (y por qué)")
        f2.grid(row=0, column=1, sticky="nsew")
        steps = [
            ("1. Dos sensibilidades por ronda",
             "NASD te dice qué sens poner. Juegas 4 partidas: A, B, B, A. El orden A-B-B-A existe para que "
             "calentar o cansarte no favorezca a ninguna."),
            ("2. Gana la que rinde mejor",
             "Se compara puntuación (lo que más pesa), "
             + ("% de primer disparo" if self.src == "openaim" else "precisión")
             + " y tiempo por kill. La ganadora se queda y la otra se acerca a la mitad."),
            ("3. Se va cerrando",
             "Empieza muy abierto (×0,5 contra ×1,5) para no dejar fuera tu sens ideal y en cada ronda se "
             "acerca más. Así encuentra el punto en pocas partidas."),
            ("4. Resultado explicado",
             "Te da la sens para VALORANT con cm/360 y eDPI, y te explica en qué se basó."),
        ]
        for t, d in steps:
            self.L(b2, t, 10, TEXT, True).pack(anchor="w", pady=(8, 0))
            self.L(b2, d, 9, DIM, wrap=380).pack(anchor="w")
        note = ("En KovaaK's: pon la escala de sensibilidad en 'Valorant' y no pauses las partidas. Cada partida "
                "guarda su sens, así que puedes cerrar NASD y seguir otro día."
                if self.src == "kovaaks" else
                "En open-aim: deja NASD abierto mientras juegas. open-aim no guarda con qué sens jugaste cada "
                "partida, así que NASD la anota en vivo. Espera el pitido antes de cambiar la sens.")
        nf = tk.Frame(b2, bg=PANEL2)
        nf.pack(fill="x", pady=(14, 0))
        self.L(nf, note, 9, YELLOW, wrap=380, bg=PANEL2).pack(anchor="w", padx=10, pady=8)
        other = "openaim" if self.src == "kovaaks" else "kovaaks"
        if other in self.coaches:
            self.L(b2, f"Tienes una prueba en curso en {SOURCES[other]['name']}. Cambia arriba para verla.",
                   9, BLUE, wrap=380).pack(anchor="w", pady=(10, 0))

    def start_session(self):
        try:
            dpi = int(float(self.inp[0].get().replace(",", ".")))
            s0 = float(self.inp[1].get().replace(",", "."))
            rounds = int(float(self.inp[2].get().replace(",", ".")))
            if not 100 <= dpi <= 32000:
                raise ValueError("El DPI debe estar entre 100 y 32000.")
            if not 0.02 <= s0 <= 5:
                raise ValueError("La sensibilidad debe estar entre 0.02 y 5.")
            if not 3 <= rounds <= 8:
                raise ValueError("Las rondas deben ser entre 3 y 8.")
            if not self.scen or self.cb.current() < 0:
                raise ValueError("Juega al menos una partida para que aparezca un escenario.")
        except ValueError as ex:
            m = str(ex)
            self.err.config(text=m if m.endswith(".") else "Revisa los números.")
            return
        sid, name, _, _ = self.scen[self.cb.current()]
        if stability(self.scen_noise.get(sid))[0] == "bad" and getattr(self, "_warned", None) != sid:
            self._warned = sid
            self.err.config(text="Ese escenario es inestable para ti: el resultado no sería fiable. "
                                 "Elige uno marcado ESTABLE, o pulsa Empezar otra vez para usarlo igual.",
                            fg=YELLOW)
            return
        self.cfg.update({"dpi": dpi, "sens": s0, "rounds": rounds, f"scenario_{self.src}": sid})
        save_json(CONFIG_PATH, self.cfg)
        c = Coach()
        c.start(self.src, sid, name, dpi, rounds, s0)
        self.coaches[self.src] = c
        save_json(state_path(self.src), c.to_dict())
        self.events[self.src] = ("Prueba iniciada. Pon la sensibilidad indicada y juega.", DIM)
        self.render()

    # --------------------------------------------------------------- coach
    def view_coach(self):
        c = self.coaches[self.src]
        cols = tk.Frame(self.content, bg=BG)
        cols.pack(fill="both", expand=True)
        cols.columnconfigure(0, weight=5, uniform="c")
        cols.columnconfigure(1, weight=5, uniform="c")
        left = tk.Frame(cols, bg=BG)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        right = tk.Frame(cols, bg=BG)
        right.grid(row=0, column=1, sticky="nsew")

        top = tk.Frame(left, bg=BG)
        top.pack(fill="x")
        self.live["round"] = tk.Label(top, text="", bg=BG, fg=TEXT, font=(NUM, 14, "bold"))
        self.live["round"].pack(side="left")
        self.B(top, "Cancelar prueba", self.cancel, "ghost", 9).pack(side="right")
        self.L(left, f"Escenario: {c.name}", 9, DIM).pack(anchor="w")
        self.live["bar"] = tk.Canvas(left, height=6, bg=PANEL2, highlightthickness=0)
        self.live["bar"].pack(fill="x", pady=(8, 12))

        f, b = self.card(left)
        f.pack(fill="x")
        where = "en KovaaK's (Settings → Sensitivity, escala Valorant)" if self.src == "kovaaks" \
            else "en open-aim (Sens tools)"
        self.L(b, f"Pon esta sensibilidad {where}:", 10, DIM, wrap=430, justify="center").pack()
        self.live["target"] = tk.Label(b, text="", bg=PANEL, fg=RED, font=(NUM, 60, "bold"))
        self.live["target"].pack()
        self.live["slot"] = self.L(b, "", 10, DIM)
        self.live["slot"].pack()
        self.live["gauge_box"] = tk.Frame(b, bg=PANEL)
        self.live["gauge_box"].pack(fill="x", pady=(8, 0))
        self.B(b, "Copiar número", self.copy_target, "ghost", 9).pack(pady=(8, 6))
        self.live["check"] = self.L(b, "", 11, GREEN, True, wrap=440, justify="center")
        self.live["check"].pack(pady=(2, 0))

        self.live["todo"] = self.L(left, "", 11, TEXT, wrap=470)
        self.live["todo"].pack(anchor="w", pady=(12, 2))
        self.live["event"] = self.L(left, "", 9, DIM, wrap=470)
        self.live["event"].pack(anchor="w")

        f3, b3 = self.card(left, "Rondas")
        f3.pack(fill="x", pady=(12, 0))
        self.live["hist"] = self.L(b3, "", 9, TEXT)
        self.live["hist"].pack(anchor="w")

        f2, b2 = self.card(right, "Ronda en juego: A contra B",
                           "Se actualiza con cada partida. La ventaja total decide la ronda.")
        f2.pack(fill="both", expand=True)
        self.live["cmp"] = tk.Frame(b2, bg=PANEL)
        self.live["cmp"].pack(fill="both", expand=True)
        self.update_coach()

    def copy_target(self):
        c = self.coaches.get(self.src)
        if c:
            self.root.clipboard_clear()
            self.root.clipboard_append(fmt(c.expected()))

    def update_coach(self):
        c = self.coaches.get(self.src)
        if not c or "target" not in self.live or not self.live["target"].winfo_exists():
            return
        src = self.sources[self.src]
        exp = c.expected()
        self.live["round"].config(text=f"Ronda {c.round + 1} de {c.rounds}  ·  partida {c.idx + 1} de {len(PATTERN)}")
        self.live["target"].config(text=fmt(exp))
        self.live["slot"].config(text=f"Opción {PATTERN[c.idx]}  ·  {sens_band(exp, c.dpi)['name']}  ·  "
                                      f"eDPI {exp * c.dpi:.0f}  ·  {cm360(exp, c.dpi):.1f} cm/360")
        gk = (round(exp, 3), c.a, c.b)
        if self.live.get("gauge_key") != gk:
            self.live["gauge_key"] = gk
            self.clear(self.live["gauge_box"])
            self.gauge(self.live["gauge_box"], exp, c.dpi,
                       marks=[(c.a, BLUE), (c.b, YELLOW)]).pack(fill="x")
        if src.error:
            self.live["check"].config(text=src.error, fg=YELLOW)
            self.live["todo"].config(text="")
        elif self.src == "openaim":
            cur = src.sens or 0.5
            if abs(cur - exp) <= SOURCES["openaim"]["tol"]:
                self.live["check"].config(text=f"Listo: open-aim tiene {fmt(cur)}: ¡listo!", fg=GREEN)
                self.live["todo"].config(text=f'Juega 1 partida completa de "{c.name}". Al terminar espera el '
                                              "pitido antes de tocar la sensibilidad.")
            else:
                self.live["check"].config(text=f"open-aim tiene {fmt(cur)}. Cámbiala a {fmt(exp)}.\n"
                                               "(puede tardar unos segundos en verse aquí)", fg=RED)
                self.live["todo"].config(text="Cambia la sensibilidad en open-aim antes de jugar.")
        else:
            last = src.sens
            same = last is not None and abs(last - exp) <= SOURCES["kovaaks"]["tol"]
            self.live["check"].config(
                text=(f"Listo: tu última partida ya fue con {fmt(last)}." if same else
                      f"Tu última partida fue con {fmt(last) if last else '?'}: cámbiala a {fmt(exp)}."),
                fg=GREEN if same else YELLOW)
            self.live["todo"].config(text=f'Juega 1 partida completa de "{c.name}" sin pausar. KovaaK\'s '
                                          "guarda la sens en cada partida, así que NASD la revisa solo.")
        msg, col = self.events.get(self.src, ("", DIM))
        self.live["event"].config(text=msg, fg=col)
        bar = self.live["bar"]
        bar.update_idletasks()
        w = bar.winfo_width()
        total = c.rounds * len(PATTERN)
        done = c.round * len(PATTERN) + c.idx
        bar.delete("all")
        bar.create_rectangle(0, 0, w * done / total, 6, fill=RED, width=0)
        lines = []
        for x in c.rounds_log:
            key = max(x.get("parts", {"score": 0}).items(), key=lambda kv: kv[1], default=("score", 0))[0]
            lines.append(f"R{x['round']}   {fmt(x['a'])} vs {fmt(x['b'])}   →  ganó {fmt(x['winner'])}  "
                         f"({x['diff_pct']:.0f}% mejor, sobre todo en {METRICS[key]['name'].lower()})")
        lines.append(f"R{c.round + 1}   {fmt(c.a)} vs {fmt(c.b)}   →  en juego")
        self.live["hist"].config(text="\n".join(lines))
        self.draw_compare(c)

    def draw_compare(self, c):
        fr = self.live["cmp"]
        key = (c.round, c.idx)
        if getattr(self, "_cmp_key", None) == (self.src, key) and fr.winfo_children():
            return
        self._cmp_key = (self.src, key)
        self.clear(fr)
        A, B = c.round_runs()
        hdr = tk.Frame(fr, bg=PANEL)
        hdr.pack(fill="x", pady=(4, 6))
        hdr.columnconfigure(0, weight=3)
        hdr.columnconfigure(1, weight=2)
        hdr.columnconfigure(2, weight=2)
        self.L(hdr, "", 9).grid(row=0, column=0)
        self.L(hdr, f"A · {fmt(c.a)}\n{len(A)}/2 partidas", 9, BLUE, True, justify="center").grid(row=0, column=1)
        self.L(hdr, f"B · {fmt(c.b)}\n{len(B)}/2 partidas", 9, YELLOW, True, justify="center").grid(row=0, column=2)
        keys = SOURCES[c.source]["table"]
        weights = SOURCES[c.source]["weights"]
        for k in keys:
            m = METRICS[k]
            row = tk.Frame(fr, bg=PANEL2)
            row.pack(fill="x", pady=2)
            row.columnconfigure(0, weight=3)
            row.columnconfigure(1, weight=2)
            row.columnconfigure(2, weight=2)
            a, b = core.metric_value(A, k), core.metric_value(B, k)
            ca, cb = TEXT, TEXT
            if a is not None and b is not None and m["better"] in ("high", "low") and a != b:
                a_better = (a > b) if m["better"] == "high" else (a < b)
                ca, cb = (GREEN, TEXT) if a_better else (TEXT, GREEN)
            w = weights.get(k)
            tag = f"  ·  pesa {w * 100:.0f}%" if w else "  ·  pista, no decide"
            self.L(row, m["name"] + tag, 10, TEXT, True, bg=PANEL2).grid(row=0, column=0, sticky="w", padx=10, pady=(6, 0))
            self.L(row, metric_text(k, a), 11, ca, True, bg=PANEL2).grid(row=0, column=1, rowspan=2)
            self.L(row, metric_text(k, b), 11, cb, True, bg=PANEL2).grid(row=0, column=2, rowspan=2)
            self.L(row, m["why"], 8, DIM, bg=PANEL2, wrap=250).grid(row=1, column=0, sticky="w", padx=10, pady=(0, 6))
        d, parts = compare(A, B, weights) if A and B else (0, {})
        tot = tk.Frame(fr, bg=PANEL)
        tot.pack(fill="x", pady=(8, 0))
        if A and B:
            lead = "A" if d >= 0 else "B"
            self.L(tot, f"Va ganando {lead} ({fmt(c.a if lead == 'A' else c.b)}) por {pct(d):.0f}%"
                   + ("  ·  muy parejo" if pct(d) < 3 else ""), 11, BLUE if lead == "A" else YELLOW, True).pack(anchor="w")
            self.L(tot, "Ojo: con pocas partidas puede cambiar. Se decide al terminar las 4.", 9, DIM).pack(anchor="w")
        else:
            self.L(tot, "Juega una partida de cada una para empezar a comparar.", 10, DIM).pack(anchor="w")

    def cancel(self):
        self.coaches.pop(self.src, None)
        try:
            os.remove(state_path(self.src))
        except OSError:
            pass
        self.render()

    # ------------------------------------------------------------ resultado
    def view_results(self):
        c, peak, path = self.results[self.src]
        cols = tk.Frame(self.content, bg=BG)
        cols.pack(fill="both", expand=True)
        cols.columnconfigure(0, weight=5, uniform="c")
        cols.columnconfigure(1, weight=5, uniform="c")
        left = tk.Frame(cols, bg=BG)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        right = tk.Frame(cols, bg=BG)
        right.grid(row=0, column=1, sticky="nsew")

        rep = sens_report(c)
        band = rep["band"]
        bcol = BAND_COLORS[band["key"]]
        f, b = self.card(left)
        f.pack(fill="x")
        self.L(b, "Tu sensibilidad para VALORANT", 10, DIM).pack()
        tk.Label(b, text=fmt(c.final), bg=PANEL, fg=RED, font=(NUM, 60, "bold")).pack()
        chip = tk.Frame(b, bg=bcol)
        chip.pack(pady=(0, 6))
        tk.Label(chip, text=band["name"].upper(), bg=bcol, fg="#0a0c14", font=(NUM, 11, "bold"),
                 padx=12, pady=3).pack()
        self.L(b, f"eDPI {band['edpi']:.0f}   ·   {rep['cm']:.1f} cm/360   ·   {c.dpi} DPI", 12).pack()
        self.gauge(b, c.final, c.dpi, marks=[(c.s0, YELLOW)]).pack(fill="x", pady=(10, 0))
        self.L(b, f"Raya amarilla = donde empezaste ({fmt(c.s0)})  ·  {SOURCES[c.source]['name']}  ·  {c.name}",
               9, DIM, wrap=450, justify="center").pack(pady=(2, 0))

        fr, br = self.card(left, f"Informe: por qué tienes {band['name'].lower()}")
        fr.pack(fill="x", pady=(12, 0))
        self.L(br, "Qué significa", 10, bcol, True).pack(anchor="w", pady=(6, 0))
        self.L(br, rep["meaning"], 9, TEXT, wrap=450).pack(anchor="w")
        self.L(br, "Por qué te salió esta", 10, bcol, True).pack(anchor="w", pady=(8, 0))
        for line in rep["why"]:
            self.L(br, line, 9, TEXT, wrap=450).pack(anchor="w", pady=(0, 2))
        self.L(br, "Cómo sacarle partido", 10, bcol, True).pack(anchor="w", pady=(8, 0))
        self.L(br, rep["tip"], 9, TEXT, wrap=450).pack(anchor="w")

        f2, b2 = self.card(left, "Puntuación media por sensibilidad",
                           "Cada punto es una sens que probaste (el punto coral grande = ganó las comparaciones). La línea discontinua es la recomendada.")
        f2.pack(fill="x", pady=(12, 0))
        cv = tk.Canvas(b2, height=170, bg=PANEL, highlightthickness=0)
        cv.pack(fill="x")
        self.root.update_idletasks()
        self.chart_sens(cv, c.summary(), c.final, getattr(c, "psa", c.final))

        row = tk.Frame(left, bg=BG)
        row.pack(fill="x", pady=(12, 0))
        self.B(row, "Nueva prueba", self.new_test).pack(side="left")
        self.L(left, f"Guardado en: {path}", 8, DIM, wrap=470).pack(anchor="w", pady=(8, 0))
        self.L(left, "Pon el número en VALORANT y juega con él al menos una semana antes de juzgarlo: "
                     "al principio cualquier sens nueva se siente rara.", 9, YELLOW, wrap=470).pack(anchor="w", pady=(4, 0))

        f3, b3 = self.card(right, "Por qué este resultado")
        f3.pack(fill="x")
        for t, d in result_notes(c):
            self.L(b3, t, 10, TEXT, True).pack(anchor="w", pady=(6, 0))
            self.L(b3, d, 9, DIM, wrap=440).pack(anchor="w")

        f4, b4 = self.card(right, "Todas las sensibilidades probadas")
        f4.pack(fill="both", expand=True, pady=(12, 0))
        keys = SOURCES[c.source]["table"]
        cols_ = ["sens", "cm", "n"] + keys
        heads = ["Sens", "cm/360", "Part."] + [METRICS[k]["short"] for k in keys]
        rows = c.summary()
        tv = ttk.Treeview(b4, columns=cols_, show="headings", height=min(7, max(1, len(rows))))
        for k, h in zip(cols_, heads):
            tv.heading(k, text=h)
            tv.column(k, width=72 if k == "sens" else 56, minwidth=40, anchor="center", stretch=True)
        for r in rows:
            vals = [fmt(r["sens"]) + (" (ganó)" if r["sens"] == getattr(c, "psa", c.final) else ""), f"{cm360(r['sens'], c.dpi):.1f}", r["n"]]
            vals += [metric_text(k, r.get("over" if k.startswith("over") else k)) for k in keys]
            tv.insert("", "end", values=vals)
        tv.pack(fill="x")
        self.L(b4, "(ganó) = la que ganó las comparaciones.", 9, DIM).pack(anchor="w", pady=(6, 0))
        self.L(b4, "Cómo leerla: busca la fila donde la puntuación es alta sin que el "
                   + METRICS[SOURCES[c.source]["over"]]["name"].lower()
                   + " se dispare. Con sens baja suele subir el tiempo por kill y con sens alta, el pasarse del blanco.",
               9, DIM, wrap=440).pack(anchor="w", pady=(8, 0))

    def new_test(self):
        self.results.pop(self.src, None)
        self.render()

    # ------------------------------------------------------------- graficas
    def chart_sens(self, cv, rows, final, psa=None):
        w = max(cv.winfo_width(), 440)
        h = int(cv.cget("height"))
        rows = [r for r in rows if r.get("score") is not None]
        if not rows:
            return
        pl, pr, pt, pb = 50, 18, 14, 28
        xs = [math.log(r["sens"]) for r in rows]
        ys = [r["score"] for r in rows]
        x0, x1 = min(xs), max(xs)
        if x1 - x0 < 1e-9:
            x0, x1 = x0 - 0.1, x1 + 0.1
        y1 = max(ys) * 1.12 or 1

        def X(x):
            return pl + (x - x0) / (x1 - x0) * (w - pl - pr)

        def Y(y):
            return h - pb - y / y1 * (h - pt - pb)

        for frac in (0, 0.5, 1):
            yy = Y(y1 * frac)
            cv.create_line(pl, yy, w - pr, yy, fill=LINE)
            cv.create_text(pl - 6, yy, text=metric_text("score", y1 * frac), fill=DIM, anchor="e", font=(FONT, 8))
        pts = sorted(zip(xs, ys, rows), key=lambda t: t[0])
        fx = math.log(final)
        if x0 <= fx <= x1:
            cv.create_line(X(fx), pt, X(fx), h - pb, fill=RED, dash=(4, 3))
            cv.create_text(X(fx) + 4, pt + 2, text=f"recomendada {fmt(final)}", fill=RED, anchor="nw", font=(FONT, 8, "bold"))
        for (xa, ya, _), (xb, yb, _) in zip(pts, pts[1:]):
            cv.create_line(X(xa), Y(ya), X(xb), Y(yb), fill="#4a5470", width=2)
        last_lab = -999
        for x, y, r in pts:
            star = psa is not None and r["sens"] == psa
            col = RED if star else TEXT
            rad = 6 if star else 4
            cv.create_oval(X(x) - rad, Y(y) - rad, X(x) + rad, Y(y) + rad, fill=col, outline="")
            if X(x) - last_lab > 36 or star:
                cv.create_text(X(x), h - pb + 12, text=fmt(r["sens"]), fill=col, font=(FONT, 8))
                last_lab = X(x)

    def chart_history(self, cv, runs):
        w = max(cv.winfo_width(), 600)
        h = int(cv.cget("height"))
        if not runs:
            return
        pl, pr, pt, pb = 54, 16, 14, 24
        ys = [r["score"] for r in runs]
        y0, y1 = min(ys) * 0.9, max(ys) * 1.05 or 1
        n = len(runs)

        def X(i):
            return pl + (i / max(1, n - 1)) * (w - pl - pr)

        def Y(y):
            return h - pb - (y - y0) / max(1e-9, (y1 - y0)) * (h - pt - pb)

        for frac in (0, 0.5, 1):
            v = y0 + (y1 - y0) * frac
            cv.create_line(pl, Y(v), w - pr, Y(v), fill=LINE)
            cv.create_text(pl - 6, Y(v), text=metric_text("score", v), fill=DIM, anchor="e", font=(FONT, 8))
        sens_vals = sorted({r.get("sens") for r in runs if r.get("sens")})
        colmap = {s: SENS_COLORS[i % len(SENS_COLORS)] for i, s in enumerate(sens_vals)} if len(sens_vals) > 1 else {}
        for i, r in enumerate(runs):
            col = colmap.get(r.get("sens"), "#7d8aa8")
            cv.create_oval(X(i) - 3, Y(r["score"]) - 3, X(i) + 3, Y(r["score"]) + 3, fill=col, outline="")
        k = max(3, n // 10)
        prev = None
        for i in range(n):
            seg = ys[max(0, i - k + 1):i + 1]
            p = (X(i), Y(sum(seg) / len(seg)))
            if prev:
                cv.create_line(*prev, *p, fill=RED, width=2)
            prev = p
        d0 = datetime.fromtimestamp(runs[0]["createdAt"] / 1000).strftime("%d/%m/%y")
        d1 = datetime.fromtimestamp(runs[-1]["createdAt"] / 1000).strftime("%d/%m/%y")
        cv.create_text(pl, h - 8, text=d0, fill=DIM, anchor="w", font=(FONT, 8))
        cv.create_text(w - pr, h - 8, text=d1, fill=DIM, anchor="e", font=(FONT, 8))
        if colmap and len(colmap) <= 8:
            x = pl + 6
            for s, col in colmap.items():
                cv.create_oval(x, pt, x + 8, pt + 8, fill=col, outline="")
                cv.create_text(x + 12, pt + 4, text=fmt(s), fill=DIM, anchor="w", font=(FONT, 8))
                x += 62

    # ------------------------------------------------------------- historial
    def view_history(self):
        src = self.sources[self.src]
        runs = src.history()
        scen = core.scenario_list(runs)
        top = tk.Frame(self.content, bg=BG)
        top.pack(fill="x")
        self.L(top, "Escenario:", 10, DIM, bg=BG).pack(side="left")
        cb = ttk.Combobox(top, state="readonly", font=(FONT, 10), width=60)
        cb["values"] = [f"{n}   ·   {k} partidas" for _, n, k, _ in scen]
        cb.pack(side="left", padx=8)
        body = tk.Frame(self.content, bg=BG)
        body.pack(fill="both", expand=True, pady=(12, 0))
        if not scen:
            self.L(body, "Todavía no hay partidas guardadas.", 11, DIM, bg=BG).pack(anchor="w")
            return
        sel = self.cfg.get(f"hist_{self.src}")
        idx = next((i for i, s in enumerate(scen) if s[0] == sel), 0)
        cb.current(idx)

        def show(_=None):
            sid = scen[cb.current()][0]
            self.cfg[f"hist_{self.src}"] = sid
            save_json(CONFIG_PATH, self.cfg)
            self.clear(body)
            self.history_body(body, [r for r in runs if r["sid"] == sid])
        cb.bind("<<ComboboxSelected>>", show)
        show()

    def history_body(self, body, runs):
        a = history_analysis(runs)
        if not a["n"]:
            self.L(body, a["verdict"], 10, DIM, bg=BG).pack(anchor="w")
            return
        stats = tk.Frame(body, bg=BG)
        stats.pack(fill="x")
        boxes = [
            ("Partidas", f"{a['n']}", "Cuantas más, más fiable es todo lo de abajo."),
            ("Mejor puntuación", metric_text("score", a["best"]), "Tu récord en este escenario."),
            ("Progreso", f"{a['progress']:+.0f}%", "Tu media reciente frente a tus primeras partidas "
                                                   "(20% del principio contra 20% del final)."),
            ("Sens usadas", (f"{fmt(a['smin'])}–{fmt(a['smax'])}" if a.get("smin") else "no se guarda"),
             "Rango de sensibilidades con las que jugaste este escenario."),
        ]
        for i, (t, v, d) in enumerate(boxes):
            stats.columnconfigure(i, weight=1, uniform="s")
            f, b = self.card(stats, pad=12)
            f.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 8, 0))
            self.L(b, t, 9, DIM, True).pack(anchor="w")
            col = TEXT if t != "Progreso" else (GREEN if a["progress"] >= 0 else RED)
            self.L(b, v, 18, col, True).pack(anchor="w")
            self.L(b, d, 8, DIM, wrap=200).pack(anchor="w")

        f, b = self.card(body, "Tu puntuación partida a partida",
                         "Puntos = cada partida. Línea roja = tu media móvil (muestra la tendencia sin el ruido "
                         "de una partida buena o mala).")
        f.pack(fill="x", pady=(12, 0))
        cv = tk.Canvas(b, height=190, bg=PANEL, highlightthickness=0)
        cv.pack(fill="x")
        self.root.update_idletasks()
        self.chart_history(cv, a["runs"])

        f2, b2 = self.card(body, "Qué dice tu historial sobre la sensibilidad")
        f2.pack(fill="x", pady=(12, 0))
        self.L(b2, a["verdict"], 10, TEXT, wrap=960).pack(anchor="w")
        if a.get("by_sens"):
            line = "   ·   ".join(f"{fmt(s)}: {v:+.0f}% ({n} part.)" for s, (v, n) in a["by_sens"].items())
            self.L(b2, line, 9, BLUE, wrap=960).pack(anchor="w", pady=(6, 0))
        self.L(b2, "Por qué no basta el historial: con el tiempo mejoras, así que las sensibilidades que usaste "
                   "hace meses parecen peores aunque no lo sean, y casi nunca se juega el mismo número de partidas "
                   "con cada sens. La Prueba guiada evita eso comparando en el mismo momento y en orden A-B-B-A.",
               9, DIM, wrap=960).pack(anchor="w", pady=(8, 0))

    # ---------------------------------------------------------------- ayuda
    def view_help(self):
        grid = tk.Frame(self.content, bg=BG)
        grid.pack(fill="both", expand=True)
        keys = ["score", "first", "accuracy", "ttk", "over_oa", "over_k", "cm360", "edpi"]
        for i, k in enumerate(keys):
            m = METRICS[k]
            grid.columnconfigure(i % 2, weight=1, uniform="h")
            f, b = self.card(grid, pad=12)
            f.grid(row=i // 2, column=i % 2, sticky="nsew", padx=(0 if i % 2 == 0 else 10, 0), pady=(0, 10))
            self.L(b, m["name"], 12, TEXT, True).pack(anchor="w")
            self.L(b, "Qué es:  " + m["what"], 9, DIM, wrap=440).pack(anchor="w", pady=(2, 0))
            self.L(b, "Por qué importa:  " + m["why"], 9, TEXT, wrap=440).pack(anchor="w", pady=(4, 0))


def naxa_icon(size=64):
    """Logo Naxa como icono: 'n' crema con punto coral sobre azul redondeado."""
    def col(x, y):
        r = size * 0.22
        cx = min(max(x, r), size - 1 - r)
        cy = min(max(y, r), size - 1 - r)
        if (x - cx) ** 2 + (y - cy) ** 2 > r * r:
            return None
        k = size / 64.0
        X, Y = x / k, y / k
        if (X - 52) ** 2 + (Y - 46) ** 2 <= 30:
            return RED
        stem = 17 <= X <= 25 and 19 <= Y <= 48
        leg = 39 <= X <= 47 and 32 <= Y <= 48
        d2 = (X - 32) ** 2 + (Y - 32) ** 2
        arch = Y <= 32 and 49 <= d2 <= 225
        return CREAM if (stem or leg or arch) else NAXA_BLUE
    img = tk.PhotoImage(width=size, height=size)
    for y in range(size):
        for x in range(size):
            c = col(x, y)
            if c:
                img.put(c, (x, y))
    return img


def main():
    try:   # que la barra de tareas use el icono propio y no el de Python
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Naxa.NASD")
    except Exception:
        pass
    root = tk.Tk()
    try:
        root._icons = [naxa_icon(64), naxa_icon(32)]
        root.iconphoto(True, *root._icons)
    except tk.TclError:
        pass
    try:
        root.tk.call("tk", "scaling", 1.25)
    except tk.TclError:
        pass
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
