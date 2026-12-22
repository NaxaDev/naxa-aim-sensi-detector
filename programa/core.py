# -*- coding: utf-8 -*-
"""Logica de Naxa Aim Sensi Detector (NASD): fuentes (open-aim, KovaaK's), coach PSA, analisis e info de metricas."""
import json
import math
import os
import re
import statistics
import time
from datetime import datetime

from ldb_reader import read_local_storage

YAW = 0.07                      # VALORANT: grados por count por unidad de sens
PATTERN = ["A", "B", "B", "A"]  # partidas por ronda


def r3(x):
    return round(float(x), 3)


def fmt(x, nd=3):
    return f"{x:.{nd}f}"


def cm360(sens, dpi):
    return 360.0 / (YAW * sens * dpi) * 2.54


def mean(vals):
    vals = [v for v in vals if isinstance(v, (int, float))]
    return statistics.mean(vals) if vals else None


# ---------------------------------------------------------------------------
# Sens baja / media / alta (por eDPI = DPI x sens de VALORANT)
# ---------------------------------------------------------------------------
BANDS = [
    # (hasta eDPI, clave, nombre, explicacion)
    (200, "baja", "Sens baja",
     "Giras con el brazo. Da control fino para clavar cabezas a distancia, pero cuesta "
     "girarse rápido si te atacan por un lado."),
    (400, "media", "Sens media",
     "El rango donde juega la mayoría de profesionales de VALORANT: mezcla control y velocidad."),
    (float("inf"), "alta", "Sens alta",
     "Giras con la muñeca. Reaccionas rápido a los lados, pero los micro-ajustes "
     "(corregir unos milímetros) son más difíciles."),
]


def sens_band(sens, dpi):
    """Devuelve dict con clave, nombre, explicacion, eDPI y si esta cerca del limite."""
    e = sens * dpi
    lo = 0
    for hi, key, name, why in BANDS:
        if e < hi:
            near = None
            if hi != float("inf") and e >= hi * 0.92:
                near = BANDS[[b[1] for b in BANDS].index(key) + 1][2].lower()
            elif lo and e < lo * 1.08:
                near = BANDS[[b[1] for b in BANDS].index(key) - 1][2].lower()
            return {"key": key, "name": name, "why": why, "edpi": e, "near": near}
        lo = hi
    return None


def band_position(sens, dpi, top=600.0):
    """Posicion 0..1 del eDPI en la barra baja-media-alta (0 a `top` eDPI)."""
    return max(0.0, min(1.0, sens * dpi / top))


# ---------------------------------------------------------------------------
# Estabilidad de un escenario: cuanto varian tus puntos de una partida a otra
# ---------------------------------------------------------------------------
STABLE, OK_NOISE = 6.0, 10.0     # % de variacion
ACCURACY_BY_NOISE = [(3, 4), (6, 6), (10, 8), (999, 10)]   # simulacion: ruido -> error tipico


def scenario_noise(runs):
    """Variacion tipica (%) de la puntuacion entre partidas seguidas con la misma sens.
    Usa diferencias entre partidas consecutivas, asi no le afecta que vayas mejorando."""
    by = {}
    for r in sorted(runs, key=lambda r: r.get("createdAt", 0)):
        sc = r.get("score")
        if isinstance(sc, (int, float)) and sc > 0:
            by.setdefault(r.get("sens"), []).append(sc)
    diffs = []
    for vals in by.values():
        diffs += [(b - a) / ((a + b) / 2) for a, b in zip(vals, vals[1:])]
    if len(diffs) < 4:
        return None
    return statistics.pstdev(diffs) / math.sqrt(2) * 100


def stability(noise):
    """(clave, texto corto, explicacion) segun la variacion."""
    if noise is None:
        return ("nodata", "sin datos", "Juega 5 partidas o más de este escenario para saber si es estable.")
    err = next(e for lim, e in ACCURACY_BY_NOISE if noise <= lim)
    if noise <= STABLE:
        return ("stable", "estable", f"Tus puntos varían {noise:.0f}% de una partida a otra. Ideal para la prueba "
                                     f"(error típico del resultado ≈ ±{err}%).")
    if noise <= OK_NOISE:
        return ("ok", "aceptable", f"Tus puntos varían {noise:.0f}% de una partida a otra. Sirve, pero el "
                                   f"resultado será menos exacto (≈ ±{err}%). Mejor uno estable.")
    return ("bad", "inestable", f"Tus puntos varían {noise:.0f}% de una partida a otra: la suerte pesa más que "
                                "la sensibilidad y el resultado no sería fiable. Elige uno estable.")


# ---------------------------------------------------------------------------
# Metricas: que son y por que importan
# ---------------------------------------------------------------------------
METRICS = {
    "score": {
        "short": "Puntos", "name": "Puntuación", "unit": "", "better": "high",
        "what": "El número final del escenario. Junta velocidad y precisión en uno solo.",
        "why": "Es la medida principal: si con una sensibilidad sacas más puntos en el mismo "
               "escenario, en general apuntas mejor con ella. Por eso es la que más pesa.",
    },
    "first": {
        "short": "1er disparo", "name": "Primer disparo", "unit": "%", "better": "high",
        "what": "Porcentaje de blancos que aciertas con el primer disparo (solo open-aim).",
        "why": "En VALORANT casi todos los duelos se ganan con el primer disparo a la cabeza. "
               "Si baja al subir la sens, esa sens es demasiado rápida para tus flicks.",
    },
    "accuracy": {
        "short": "Precisión", "name": "Precisión", "unit": "%", "better": "high",
        "what": "Aciertos divididos entre todos los disparos.",
        "why": "Mide lo controlada que es tu mira. Una sens muy alta suele bajar la precisión "
               "porque los micro-ajustes se vuelven difíciles.",
    },
    "ttk": {
        "short": "T. kill", "name": "Tiempo por kill", "unit": "ms", "better": "low",
        "what": "Tiempo medio que tardas en eliminar cada blanco.",
        "why": "Si es alto con una sens baja, tu brazo no llega a tiempo: esa sens es demasiado "
               "lenta. Menos es mejor.",
    },
    "over_oa": {
        "short": "Overflick", "name": "Overflick", "unit": "%", "better": "info",
        "what": "Porcentaje de flicks en los que te pasaste del blanco (open-aim).",
        "why": "Es la pista más directa de si la sens es alta. Si sube mucho al subir la sens, "
               "te estás pasando. Si está casi en 0 pero tardas mucho, te quedas corto (sens baja).",
    },
    "over_k": {
        "short": "Overshots", "name": "Overshots por kill", "unit": "", "better": "info",
        "what": "Veces que tu mira pasa de largo por un blanco, por cada kill (KovaaK's).",
        "why": "Igual que el overflick: si crece con la sens, te pasas del blanco. "
               "Se muestra como pista, no decide la ronda.",
    },
    "cm360": {
        "short": "cm/360", "name": "cm/360", "unit": "cm", "better": "info",
        "what": "Centímetros que mueves el mouse para girar 360° en el juego.",
        "why": "Es la sensibilidad 'real': no depende del juego ni del DPI. Sirve para "
               "llevar tu sens a cualquier juego o mouse sin que cambie la sensación.",
    },
    "edpi": {
        "short": "eDPI", "name": "eDPI", "unit": "", "better": "info",
        "what": "DPI × sensibilidad de VALORANT.",
        "why": "Sirve para comparar con otros jugadores que usan otro DPI. La mayoría de "
               "profesionales de VALORANT juega más o menos entre 200 y 400 eDPI.",
    },
}

SOURCES = {
    "openaim": {
        "name": "open-aim",
        "weights": {"score": 0.60, "first": 0.25, "ttk": 0.15},
        "over": "over_oa",
        "table": ["score", "first", "accuracy", "ttk", "over_oa"],
        "tol": 0.0006,
    },
    "kovaaks": {
        "name": "KovaaK's",
        "weights": {"score": 0.70, "accuracy": 0.20, "ttk": 0.10},
        "over": "over_k",
        "table": ["score", "accuracy", "ttk", "over_k"],
        "tol": 0.0015,
    },
}


# ---------------------------------------------------------------------------
# Fuente: open-aim (localStorage de Electron)
# ---------------------------------------------------------------------------
def default_openaim_dir():
    env = os.environ.get("SENSCOACH_LDB")
    if env:
        return env
    return os.path.join(os.environ.get("APPDATA", ""), "AimTrainer", "Local Storage", "leveldb")


class OpenAimSource:
    key = "openaim"

    def __init__(self, folder=None):
        self.folder = folder or default_openaim_dir()
        self.known = None
        self.prev_sens = None
        self.sens = None
        self.runs = {}
        self.error = None

    def exists(self):
        return os.path.isdir(self.folder)

    def _read(self):
        raw = read_local_storage(self.folder, with_seq=True)
        best = {}
        for (origin, key), (seq, val) in raw.items():
            if key not in best or seq > best[key][0]:
                best[key] = (seq, val)
        sens, sens_seq = 0.5, 0
        if "al-sensitivity-v1" in best:
            sens_seq, v = best["al-sensitivity-v1"]
            try:
                f = float(v)
                if 0.001 <= f <= 10:
                    sens = f
            except ValueError:
                pass
        runs, runs_seq = {}, 0
        for key in ("al-workshop-runs-v1", "al-pw-runs-v1"):
            if key not in best:
                continue
            seq, v = best[key]
            runs_seq = max(runs_seq, seq)
            try:
                data = json.loads(v)
            except ValueError:
                continue
            items = data if isinstance(data, list) else [
                r for e in data.values() if isinstance(e, dict) for r in e.get("runs", [])]
            for r in items:
                if isinstance(r, dict) and "id" in r and "deletedAt" not in r:
                    runs.setdefault(r["id"], r)
        return sens, sens_seq, runs, runs_seq

    @staticmethod
    def to_run(r, sens):
        acc = r.get("accuracy")
        return {
            "id": "oa:" + str(r.get("id")), "source": "openaim",
            "sid": r.get("shareCode") or r.get("name"), "scenario": r.get("name", "?"),
            "createdAt": r.get("createdAt", 0), "sens": sens, "dpi": None,
            "score": r.get("score"), "accuracy": acc, "ttk": r.get("avgKillTime") or None,
            "first": r.get("firstShotHitRate"), "over": r.get("overshootRatio"),
            "kills": r.get("killed"), "timed": r.get("end") == "time", "seconds": r.get("seconds"),
        }

    def poll(self):
        """Devuelve lista de partidas nuevas (con la sens con la que se jugaron)."""
        if not self.exists():
            self.error = "No encuentro open-aim en esta PC."
            return []
        try:
            sens, sens_seq, raw_runs, runs_seq = self._read()
        except Exception as ex:
            self.error = f"No pude leer open-aim ({type(ex).__name__}). Reintentando..."
            return []
        self.error = None
        new = []
        if self.known is None:
            self.known = set(raw_runs)
        else:
            fresh = sorted((r for i, r in raw_runs.items() if i not in self.known),
                           key=lambda r: r.get("createdAt", 0))
            self.known.update(r["id"] for r in fresh)
            used = sens
            if fresh and self.prev_sens is not None and sens != self.prev_sens and sens_seq > runs_seq:
                used = self.prev_sens   # cambiaste la sens despues de terminar la partida
            new = [self.to_run(r, used) for r in fresh]
        self.prev_sens = sens
        self.sens = sens
        self.runs = raw_runs
        return new

    def scenarios(self):
        return scenario_list([self.to_run(r, None) for r in self.runs.values()])

    def history(self):
        return [self.to_run(r, None) for r in self.runs.values()]   # sin sens por partida


# ---------------------------------------------------------------------------
# Fuente: KovaaK's (CSV de la carpeta stats)
# ---------------------------------------------------------------------------
def default_kovaaks_dirs():
    env = os.environ.get("SENSCOACH_KOVAAKS")
    if env:
        return [env]
    tail = os.path.join("steamapps", "common", "FPSAimTrainer", "FPSAimTrainer", "stats")
    roots = [r"C:\Program Files (x86)\Steam", r"C:\Program Files\Steam"]
    for d in "CDEFGH":
        roots += [fr"{d}:\SteamLibrary", fr"{d}:\Steam", fr"{d}:\Games\Steam", fr"{d}:\Juegos\Steam"]
    return [os.path.join(r, tail) for r in roots]


def kovaaks_to_valorant(scale, sens, dpi):
    s = (scale or "").strip().lower()
    try:
        sens = float(sens)
    except (TypeError, ValueError):
        return None
    if sens <= 0:
        return None
    if s.startswith("valorant"):
        return sens
    if s in ("cs2", "csgo", "cs:go", "source", "quake/source", "apex", "apex legends", "counter-strike 2"):
        return sens / 3.181818
    if s.startswith("overwatch"):
        return sens / 10.6
    if s.startswith("cm/360") and dpi:
        return 360 * 2.54 / (YAW * float(dpi) * sens)
    if s.startswith("in/360") and dpi:
        return 360 / (YAW * float(dpi) * sens)
    return None


FNAME = re.compile(r"^(.*) - (?:Challenge|Free Play|Freeplay|Practice) - (\d{4}\.\d\d\.\d\d-\d\d\.\d\d\.\d\d) Stats\.csv$")


def parse_kovaaks_file(path):
    name = os.path.basename(path)
    m = FNAME.match(name)
    if not m:
        return None
    kv = {}
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            p = line.rstrip("\r\n").split(",")
            if len(p) >= 2 and p[0].endswith(":"):
                kv[p[0][:-1].strip()] = p[1].strip()

    def num(k):
        try:
            return float(kv.get(k, ""))
        except ValueError:
            return None
    try:
        ts = datetime.strptime(m.group(2), "%Y.%m.%d-%H.%M.%S").timestamp() * 1000
    except ValueError:
        ts = os.path.getmtime(path) * 1000
    dpi = num("DPI")
    scale = kv.get("Sens Scale", "")
    sens = kovaaks_to_valorant(scale, kv.get("Horiz Sens"), dpi)
    hits, miss = num("Hit Count"), num("Miss Count")
    kills = num("Kills")
    acc = hits / (hits + miss) * 100 if hits is not None and miss is not None and hits + miss > 0 else None
    over = num("Total Overshots")
    att = num("Avg TTK")
    return {
        "id": "kv:" + name, "source": "kovaaks", "sid": m.group(1), "scenario": m.group(1),
        "createdAt": ts, "sens": r3(sens) if sens else None, "sens_raw": kv.get("Horiz Sens"),
        "scale": scale, "dpi": int(dpi) if dpi else None, "score": num("Score"), "accuracy": acc,
        "ttk": att * 1000 if att and kills else None, "first": None,
        "over": over / kills if over is not None and kills else None,
        "kills": kills, "timed": True, "seconds": num("Fight Time"),
        "paused": (num("Pause Count") or 0) > 0,
    }


class KovaaksSource:
    key = "kovaaks"

    def __init__(self, folder=None):
        self.folder = folder or self.detect()
        self.cache = {}     # nombre -> (mtime, run)
        self.known = None
        self.error = None

    @staticmethod
    def detect():
        for d in default_kovaaks_dirs():
            if os.path.isdir(d):
                return d
        return default_kovaaks_dirs()[0]

    def exists(self):
        return bool(self.folder) and os.path.isdir(self.folder)

    def _scan(self):
        names = [n for n in os.listdir(self.folder) if n.endswith("Stats.csv")]
        for n in names:
            p = os.path.join(self.folder, n)
            try:
                mt = os.path.getmtime(p)
            except OSError:
                continue
            c = self.cache.get(n)
            if c and c[0] == mt:
                continue
            try:
                run = parse_kovaaks_file(p)
            except Exception:
                continue        # archivo a medio escribir: se intenta en la siguiente lectura
            if run:
                self.cache[n] = (mt, run)

    def poll(self):
        if not self.exists():
            self.error = "No encuentro la carpeta de estadísticas de KovaaK's."
            return []
        try:
            self._scan()
        except Exception as ex:
            self.error = f"No pude leer KovaaK's ({type(ex).__name__}). Reintentando..."
            return []
        self.error = None
        ids = {r["id"] for _, r in self.cache.values()}
        if self.known is None:
            self.known = ids
            return []
        new = sorted((r for _, r in self.cache.values() if r["id"] not in self.known),
                     key=lambda r: r["createdAt"])
        self.known |= {r["id"] for r in new}
        return new

    def all_runs(self):
        return sorted((r for _, r in self.cache.values()), key=lambda r: r["createdAt"])

    @property
    def sens(self):
        runs = self.all_runs()
        return runs[-1]["sens"] if runs else None

    @property
    def dpi(self):
        runs = self.all_runs()
        return runs[-1]["dpi"] if runs else None

    def scenarios(self):
        return scenario_list(self.all_runs())

    def history(self):
        return self.all_runs()


def scenario_list(runs):
    """[(sid, nombre, partidas, tiempo_fijo)] ordenado por partidas jugadas."""
    agg = {}
    for r in runs:
        a = agg.setdefault(r["sid"], {"name": r["scenario"], "n": 0, "timed": 0})
        a["n"] += 1
        a["timed"] += 1 if r.get("timed") else 0
    out = [(sid, a["name"], a["n"], a["timed"] >= max(1, a["n"] // 2)) for sid, a in agg.items()]
    out.sort(key=lambda x: (-x[3], -x[2]))
    return out


# ---------------------------------------------------------------------------
# Comparacion y coach PSA
# ---------------------------------------------------------------------------
def metric_value(runs, key):
    k = "over" if key.startswith("over") else key
    return mean(r.get(k) for r in runs)


def compare(A, B, weights):
    """Devuelve (d, partes). d>0 si A fue mejor. partes: {metrica: log-ventaja de A}."""
    parts = {}
    for k, w in weights.items():
        a, b = metric_value(A, k), metric_value(B, k)
        if a is None or b is None:
            continue
        if METRICS[k]["better"] == "low":
            if a > 0 and b > 0:
                parts[k] = math.log(b / a)
        else:
            eps = max(1.0, 0.01 * max(abs(a), abs(b)))
            if k in ("first", "accuracy"):
                eps = 5.0
            parts[k] = math.log((max(a, 0) + eps) / (max(b, 0) + eps))
    if not parts:
        return 0.0, parts
    tw = sum(weights[k] for k in parts)
    return sum(weights[k] * v for k, v in parts.items()) / tw, parts


def pct(d):
    return (math.exp(abs(d)) - 1) * 100


class Coach:
    def __init__(self):
        self.active = False
        self.done = False

    def start(self, source, sid, name, dpi, rounds, s0):
        self.source = source
        self.active, self.done = True, False
        self.sid, self.name = sid, name
        self.dpi, self.rounds, self.s0 = int(dpi), int(rounds), r3(s0)
        self.round, self.idx = 0, 0
        self.a, self.b = r3(s0 * 0.5), r3(s0 * 1.5)
        self.runs, self.rounds_log = [], []
        self.seen = []
        self.final = None
        self.started_at = time.time() * 1000

    def to_dict(self):
        return dict(self.__dict__)

    @classmethod
    def from_dict(cls, d):
        c = cls()
        c.__dict__.update(d)
        return c

    @property
    def weights(self):
        return SOURCES[self.source]["weights"]

    def expected(self):
        return self.a if PATTERN[self.idx] == "A" else self.b

    def on_run(self, run):
        """Devuelve (tipo, mensaje). tipo: ok | round | done | other | wrong | ignored."""
        if not self.active or self.done or run["id"] in self.seen:
            return "ignored", ""
        if run.get("createdAt", 0) < self.started_at - 5000:
            return "ignored", ""
        self.seen.append(run["id"])
        if run["sid"] != self.sid:
            return "other", f'La partida de "{run["scenario"]}" no cuenta: la prueba es en "{self.name}".'
        exp = self.expected()
        tol = SOURCES[self.source]["tol"]
        if run.get("sens") is None:
            return "wrong", ("No pude leer la sensibilidad de esa partida. En KovaaK's usa la escala "
                             "de sensibilidad 'Valorant'.")
        if abs(run["sens"] - exp) > tol:
            return "wrong", (f"Esa partida no cuenta: la jugaste con {fmt(run['sens'])} y tocaba "
                             f"{fmt(exp)}. Repítela con {fmt(exp)}.")
        if run.get("paused"):
            return "wrong", "Esa partida tuvo pausas, así que no cuenta (falsearía el resultado). Repítela."
        rec = dict(run)
        rec.update({"sens": exp, "round": self.round, "slot": PATTERN[self.idx]})
        self.runs.append(rec)
        self.idx += 1
        msg = f"Partida registrada con {fmt(exp)}: {run.get('score') or 0:.0f} puntos."
        if self.idx < len(PATTERN):
            return "ok", msg
        return self._close_round(msg)

    def round_runs(self, rnd=None):
        rnd = self.round if rnd is None else rnd
        rr = [r for r in self.runs if r["round"] == rnd]
        return [r for r in rr if r["slot"] == "A"], [r for r in rr if r["slot"] == "B"]

    def _close_round(self, msg):
        A, B = self.round_runs()
        d, parts = compare(A, B, self.weights)
        w, l = (self.a, self.b) if d >= 0 else (self.b, self.a)
        self.rounds_log.append({"round": self.round + 1, "a": self.a, "b": self.b, "winner": w,
                                "diff_pct": round(pct(d), 1),
                                "parts": {k: round(v if d >= 0 else -v, 4) for k, v in parts.items()}})
        self.round += 1
        self.idx = 0
        nb = r3((w + l) / 2)
        if self.round >= self.rounds or nb == w:
            self.done = True
            self.psa = w
            self.peak = peak_of_curve(self.runs)
            lo, hi = min(w, l), max(w, l)
            if self.peak and lo * 0.8 <= self.peak <= hi * 1.25:
                self.final = r3(math.sqrt(w * self.peak))
            else:
                self.final = w
            return "done", msg + f" Ronda terminada: ganó {fmt(w)}. ¡Prueba completa!"
        self.a, self.b = w, nb
        return "round", msg + f" Ronda terminada: ganó {fmt(w)} ({pct(d):.0f}% mejor)."

    def summary(self):
        by = {}
        for r in self.runs:
            by.setdefault(r["sens"], []).append(r)
        rows = []
        for s in sorted(by):
            rs = by[s]
            row = {"sens": s, "n": len(rs), "wins": sum(1 for x in self.rounds_log if x["winner"] == s)}
            for k in ("score", "first", "accuracy", "ttk", "over"):
                row[k] = mean(r.get(k) for r in rs)
            rows.append(row)
        return rows


def peak_of_curve(runs):
    """Ajusta puntuacion relativa ~ c0 + c1*ln(s) + c2*ln(s)^2 y devuelve el pico."""
    pts = [(math.log(r["sens"]), r["score"]) for r in runs
           if isinstance(r.get("score"), (int, float)) and r.get("sens")]
    if len(pts) < 8 or len({round(x, 4) for x, _ in pts}) < 3:
        return None
    m = statistics.mean(y for _, y in pts) or 1.0
    pts = [(x, y / m) for x, y in pts]
    S = [[0.0] * 3 for _ in range(3)]
    T = [0.0] * 3
    for x, y in pts:
        v = (1.0, x, x * x)
        for i in range(3):
            T[i] += v[i] * y
            for j in range(3):
                S[i][j] += v[i] * v[j]
    M = [S[i] + [T[i]] for i in range(3)]
    for c in range(3):
        p = max(range(c, 3), key=lambda r: abs(M[r][c]))
        if abs(M[p][c]) < 1e-12:
            return None
        M[c], M[p] = M[p], M[c]
        for r in range(3):
            if r != c:
                f = M[r][c] / M[c][c]
                M[r] = [M[r][k] - f * M[c][k] for k in range(4)]
    c0, c1, c2 = (M[i][3] / M[i][i] for i in range(3))
    if c2 >= 0:
        return None
    xv = -c1 / (2 * c2)
    xs = [x for x, _ in pts]
    if not min(xs) <= xv <= max(xs):
        return None
    return math.exp(xv)


def sens_report(coach):
    """Informe final: que tipo de sens es y por que te salio esa. Devuelve dict."""
    c = coach
    b = sens_band(c.final, c.dpi)
    cm = cm360(c.final, c.dpi)
    rep = {"band": b, "cm": cm, "edpi": b["edpi"]}
    rep["meaning"] = (f"Con {fmt(c.final)} a {c.dpi} DPI mueves el mouse {cm:.0f} cm para dar una vuelta completa "
                      f"(eDPI {b['edpi']:.0f}). " + b["why"])
    if b["near"]:
        rep["meaning"] += f" Estás cerca del límite con la {b['near']}, así que tiene algo de las dos."
    # Por que: que paso con las sens mas bajas y mas altas que probaste
    rows = [r for r in c.summary() if r.get("score")]
    why = []
    if rows:
        ref = min(rows, key=lambda r: abs(math.log(r["sens"] / c.final)))
        lows = [r for r in rows if r["sens"] < ref["sens"] * 0.97]
        highs = [r for r in rows if r["sens"] > ref["sens"] * 1.03]
        if lows:
            lo = min(lows, key=lambda r: r["sens"])
            d = (lo["score"] / ref["score"] - 1) * 100
            t = f"Con una sens más baja ({fmt(lo['sens'])}) sacaste {abs(d):.0f}% {'menos' if d < 0 else 'más'} puntos"
            if lo.get("ttk") and ref.get("ttk") and lo["ttk"] > ref["ttk"] * 1.05:
                t += f" y tardabas más por kill ({lo['ttk']:.0f} ms contra {ref['ttk']:.0f} ms): el brazo no llegaba a tiempo"
            why.append(t + ".")
        if highs:
            hi = max(highs, key=lambda r: r["sens"])
            d = (hi["score"] / ref["score"] - 1) * 100
            t = f"Con una sens más alta ({fmt(hi['sens'])}) sacaste {abs(d):.0f}% {'menos' if d < 0 else 'más'} puntos"
            if hi.get("over") is not None and ref.get("over") is not None and hi["over"] > ref["over"] * 1.2 + 0.01:
                t += " y te pasabas más del blanco: la mira iba demasiado rápida para tus correcciones"
            elif hi.get("accuracy") and ref.get("accuracy") and hi["accuracy"] < ref["accuracy"] - 2:
                t += f" y bajó tu precisión ({hi['accuracy']:.0f}% contra {ref['accuracy']:.0f}%)"
            why.append(t + ".")
    if why:
        why.append(f"Tu punto de equilibrio entre control y velocidad está en {fmt(c.final)}, y eso cae en "
                   f"{b['name'].lower()}.")
    else:
        why.append("Las comparaciones de la prueba eligieron este valor como el que mejor rindió.")
    rep["why"] = why
    tips = {
        "baja": "Juega con el brazo y apoya el antebrazo en la mesa; necesitas un mousepad grande (≥ 40 cm de ancho).",
        "media": "Combina brazo para girar y muñeca para ajustar. Un mousepad mediano o grande va bien.",
        "alta": "Juega más con la muñeca y los dedos. Cuida no tensar la mano: la tensión hace que te pases del blanco.",
    }
    rep["tip"] = tips[b["key"]]
    return rep


def result_notes(coach, peak=None):
    """Explicaciones del resultado final: lista de (titulo, texto)."""
    c = coach
    psa = getattr(c, "psa", c.final)
    peak = getattr(c, "peak", peak)
    notes = []
    rows = c.summary()
    wins = len([x for x in c.rounds_log if x["winner"] == psa])
    txt = (f"Las comparaciones A contra B fueron cerrando la búsqueda hasta {fmt(psa)}, que ganó {wins} "
           f"ronda{'s' if wins != 1 else ''}.")
    if peak and abs(c.final - psa) > 0.0005:
        txt += (f" Además, juntando todas tus partidas, la puntuación es más alta alrededor de {fmt(peak)}. "
                f"El resultado combina los dos ({fmt(c.final)}), que en pruebas simuladas es más exacto que "
                "cualquiera de ellos por separado.")
    elif peak:
        txt += f" La curva de todas tus partidas apunta al mismo sitio ({fmt(peak)}), así que es fiable."
    else:
        txt += (" No hubo datos suficientes para la curva de todas las partidas, así que el resultado "
                "es el de las comparaciones.")
    notes.append(("Por qué este número", txt))
    if c.rounds_log and c.rounds_log[-1]["diff_pct"] < 3:
        notes.append(("Final muy parejo",
                      "Las últimas sensibilidades rindieron casi igual. No es malo: cualquier valor cercano te va "
                      "a ir igual de bien, así que si dudas elige el que te resulte más cómodo."))
    ok = SOURCES[c.source]["over"]
    ov = [r for r in rows if r.get("over") is not None]
    if len(ov) >= 3:
        lo, hi = ov[0], ov[-1]
        if hi["over"] > lo["over"] * 1.3 and hi["over"] - lo["over"] > (5 if c.source == "openaim" else 0.3):
            u = "%" if c.source == "openaim" else " por kill"
            notes.append(("Con sens alta te pasas del blanco",
                          f"{METRICS[ok]['name']}: {lo['over']:.1f}{u} con {fmt(lo['sens'])} y "
                          f"{hi['over']:.1f}{u} con {fmt(hi['sens'])}. Es la señal típica de una sens demasiado "
                          "rápida para ti, y por eso la búsqueda no subió más."))
    tt = [r for r in rows if r.get("ttk")]
    if len(tt) >= 3:
        mid = min(tt, key=lambda r: abs(r["sens"] - c.final))
        if tt[0]["ttk"] > mid["ttk"] * 1.15 and tt[0]["sens"] < mid["sens"]:
            notes.append(("Con sens baja eres más lento",
                          f"Con {fmt(tt[0]['sens'])} tardas {tt[0]['ttk']:.0f} ms por kill y con "
                          f"{fmt(mid['sens'])}, {mid['ttk']:.0f} ms. El brazo no llega a tiempo, y por eso "
                          "la búsqueda no bajó más."))
    return notes


# ---------------------------------------------------------------------------
# Historial
# ---------------------------------------------------------------------------
def history_analysis(runs):
    """Analiza las partidas de UN escenario. Devuelve dict con veredicto y datos."""
    runs = [r for r in runs if isinstance(r.get("score"), (int, float))]
    runs.sort(key=lambda r: r["createdAt"])
    n = len(runs)
    out = {"n": n, "runs": runs, "by_sens": {}}
    if n == 0:
        out["verdict"] = "Todavía no hay partidas de este escenario."
        return out
    k = max(1, n // 5)
    first = statistics.mean(r["score"] for r in runs[:k])
    last = statistics.mean(r["score"] for r in runs[-k:])
    out["first"], out["last"] = first, last
    out["progress"] = (last / first - 1) * 100 if first else 0
    out["best"] = max(r["score"] for r in runs)
    sens = [r["sens"] for r in runs if r.get("sens")]
    if not sens:
        out["verdict"] = ("open-aim no guarda con qué sensibilidad jugaste cada partida, así que aquí solo "
                          "se ve tu progreso. Para comparar sensibilidades usa la Prueba guiada.")
        return out
    out["smin"], out["smax"] = min(sens), max(sens)
    span = out["smax"] / out["smin"] - 1
    if n >= 6 and span >= 0.08:
        xs = list(range(n))
        mx, my = statistics.mean(xs), statistics.mean(r["score"] for r in runs)
        sxx = sum((x - mx) ** 2 for x in xs) or 1
        slope = sum((x - mx) * (r["score"] - my) for x, r in zip(xs, runs)) / sxx
        by = {}
        for x, r in zip(xs, runs):
            if not r.get("sens"):
                continue
            expv = my + slope * (x - mx)
            rel = (r["score"] / expv - 1) * 100 if expv > 0 else 0
            by.setdefault(r["sens"], []).append(rel)
        out["by_sens"] = {s: (statistics.mean(v), len(v)) for s, v in sorted(by.items())}
    if span < 0.08:
        out["verdict"] = (f"Todas tus partidas de este escenario usan casi la misma sensibilidad "
                          f"({fmt(out['smin'])}–{fmt(out['smax'])}). Con eso no se puede saber si otra te iría "
                          "mejor: para eso está la Prueba guiada. Lo que sí muestra es tu progreso.")
    else:
        good = [(s, v) for s, v in out["by_sens"].items() if v[1] >= 3]
        if len(good) >= 2:
            s, (v, c) = max(good, key=lambda x: x[1][0])
            out["best_sens"] = s
            out["verdict"] = (f"Descontando que vas mejorando con el tiempo, rindes mejor con {fmt(s)} "
                              f"({v:+.0f}% sobre tu nivel de ese momento, {c} partidas). Tómalo como pista: "
                              "el historial no es una prueba controlada.")
        else:
            out["verdict"] = ("Has usado varias sensibilidades, pero con pocas partidas en cada una. "
                              "Usa la Prueba guiada para una respuesta fiable.")
    return out
