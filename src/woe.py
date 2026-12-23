"""Binning, WOE (Weight of Evidence), IV (Information Value) y PSI.

Convenciones
------------
* y = 1 es "malo" (default) y y = 0 es "bueno".
* WOE_i = ln(%buenos_i / %malos_i). Positivo = zona segura; negativo = zona de riesgo.
* IV    = sum_i (%buenos_i - %malos_i) * WOE_i.
* PSI   = sum_i (%actual_i - %esperado_i) * ln(%actual_i / %esperado_i).
* Los bins se aprenden SOLO con datos de entrenamiento (2023) y se guardan como
  un dict JSON-serializable ("spec") que luego se aplica tal cual a 2024.

Un spec tiene esta forma:
    numérica:   {"tipo": "numerica", "cortes": [c1, c2, ...], "woe": {etiqueta: woe}}
                bins = (-inf, c1], (c1, c2], ..., (ck, +inf) y un bin "Nulo" aparte.
    categórica: {"tipo": "categorica", "mapa": {categoria: grupo}, "defecto": grupo,
                 "woe": {grupo: woe}}
"""
from __future__ import annotations

import numpy as np
import pandas as pd

ETIQUETA_NULO = "Nulo"
SUAVIZADO = 0.5  # se suma a buenos y malos de un bin que tenga 0 en alguno de los dos


# --------------------------------------------------------------------------- utilidades


def _etiquetas_numericas(cortes: list[float]) -> list[str]:
    """Etiquetas legibles de los intervalos definidos por los cortes."""
    bordes = [-np.inf, *cortes, np.inf]
    etiquetas = []
    for i, (lo, hi) in enumerate(zip(bordes[:-1], bordes[1:])):
        izq = "-inf" if np.isinf(lo) else f"{lo:g}"
        der = "+inf" if np.isinf(hi) else f"{hi:g}"
        etiquetas.append(f"{i:02d}: ({izq}, {der}]")
    return etiquetas


def asignar_bin(x: pd.Series, spec: dict) -> pd.Series:
    """Devuelve la etiqueta de bin de cada valor según el spec (sirve para 2023 y 2024)."""
    if spec["tipo"] == "numerica":
        cortes = spec["cortes"]
        etiquetas = _etiquetas_numericas(cortes)
        valores = pd.to_numeric(x, errors="coerce").astype(float).to_numpy()
        idx = np.searchsorted(np.asarray(cortes, dtype=float), valores, side="left")
        res = pd.Series(np.asarray(etiquetas, dtype=object)[idx], index=x.index)
        return res.where(x.notna(), ETIQUETA_NULO)
    # categórica: categorías no vistas en entrenamiento van al grupo por defecto
    texto = x.astype("string").fillna(ETIQUETA_NULO)
    return texto.map(spec["mapa"]).fillna(spec["defecto"]).astype(object)


def tabla_woe(bins: pd.Series, y: pd.Series) -> pd.DataFrame:
    """Tabla WOE: n, malos, buenos, tasa de default, %buenos, %malos, WOE e IV parcial."""
    df = pd.DataFrame({"bin": bins.to_numpy(), "y": y.to_numpy()})
    t = df.groupby("bin", sort=True)["y"].agg(n="size", malos="sum")
    t["buenos"] = t["n"] - t["malos"]
    # Suavizado solo donde haría falta (evita ln(0) = infinito)
    vacio = (t["malos"] == 0) | (t["buenos"] == 0)
    b = t["buenos"] + np.where(vacio, SUAVIZADO, 0)
    m = t["malos"] + np.where(vacio, SUAVIZADO, 0)
    t["tasa_default_%"] = 100 * t["malos"] / t["n"]
    t["%buenos"] = b / b.sum()
    t["%malos"] = m / m.sum()
    t["woe"] = np.log(t["%buenos"] / t["%malos"])
    t["iv_parcial"] = (t["%buenos"] - t["%malos"]) * t["woe"]
    t["suavizado"] = np.where(vacio, "sí (+0.5)", "no")
    return t


def iv(t: pd.DataFrame) -> float:
    return float(t["iv_parcial"].sum())


def psi(esperado: pd.Series, actual: pd.Series, eps: float = 1e-4) -> float:
    """PSI entre dos distribuciones de bins (conteos o proporciones, mismo índice)."""
    idx = esperado.index.union(actual.index)
    e = esperado.reindex(idx, fill_value=0).astype(float)
    a = actual.reindex(idx, fill_value=0).astype(float)
    e = (e / e.sum()).clip(lower=eps)
    a = (a / a.sum()).clip(lower=eps)
    return float(((a - e) * np.log(a / e)).sum())


def interpretar_iv(valor: float) -> str:
    if valor < 0.02:
        return "inútil"
    if valor < 0.1:
        return "débil"
    if valor < 0.3:
        return "media"
    if valor < 0.5:
        return "fuerte"
    return "muy fuerte (revisar leakage)"


def interpretar_psi(valor: float) -> str:
    if valor < 0.1:
        return "estable"
    if valor < 0.25:
        return "cambio moderado"
    return "cambio fuerte"


# --------------------------------------------------------------------------- binning


def _cumple_minimos(t: pd.DataFrame, n_total: int, malos_total: int,
                    min_pct_pob: float, min_pct_malos: float) -> pd.Series:
    return (t["n"] >= min_pct_pob * n_total) & (t["malos"] >= min_pct_malos * malos_total)


def binning_numerico(x: pd.Series, y: pd.Series, n_inicial: int = 10, max_bins: int = 6,
                     min_pct_pob: float = 0.05, min_pct_malos: float = 0.05) -> dict:
    """Binning supervisado de una variable numérica.

    1. Cortes iniciales por cuantiles (n_inicial grupos de igual tamaño).
    2. Fusiona bins adyacentes hasta que:
       a) cada bin tenga >= min_pct_pob de la población y >= min_pct_malos de los malos,
       b) la tasa de default sea monótona (dirección = signo de la correlación x-y),
       c) haya como máximo max_bins bins.
       En cada paso se fusiona el par adyacente con tasas de default más parecidas
       entre los que violan alguna condición (fusión "más barata").
    Los nulos NO participan: quedan en su propio bin.
    """
    mask = x.notna()
    xv, yv = x[mask].astype(float), y[mask]
    n_total, malos_total = len(xv), int(yv.sum())
    cortes = sorted(set(np.quantile(xv, np.linspace(0, 1, n_inicial + 1)[1:-1]).tolist()))
    # el último corte no puede ser el máximo (dejaría un bin vacío)
    cortes = [c for c in cortes if c < xv.max()]
    direccion = np.sign(np.corrcoef(xv, yv)[0, 1]) or 1.0

    while True:
        etq = _etiquetas_numericas(cortes)
        bins = pd.Series(np.asarray(etq, dtype=object)[np.searchsorted(cortes, xv, side="left")],
                         index=xv.index)
        t = (pd.DataFrame({"bin": bins, "y": yv}).groupby("bin")["y"]
             .agg(n="size", malos="sum").reindex(etq, fill_value=0))
        tasa = (t["malos"] / t["n"].where(t["n"] > 0)).fillna(0).to_numpy()
        if len(cortes) == 0:
            break
        ok_min = _cumple_minimos(t, n_total, malos_total, min_pct_pob, min_pct_malos).to_numpy()
        dif = np.diff(tasa) * direccion          # debe ser >= 0 si es monótona
        candidatos = set()
        for i in range(len(tasa)):               # bins pequeños: fusionar con un vecino
            if not ok_min[i]:
                candidatos.update({i - 1, i} & set(range(len(cortes))))
        candidatos.update(np.where(dif < 0)[0].tolist())   # pares no monótonos
        if not candidatos and len(tasa) > max_bins:
            candidatos = set(range(len(cortes)))
        if not candidatos:
            break
        # par adyacente (i, i+1) con tasas más parecidas -> se elimina el corte i
        i = min(candidatos, key=lambda k: abs(tasa[k + 1] - tasa[k]))
        cortes.pop(i)
    return {"tipo": "numerica", "cortes": [float(c) for c in cortes]}


def binning_categorico(x: pd.Series, y: pd.Series, min_pct_pob: float = 0.05,
                       min_pct_malos: float = 0.05, max_bins: int = 6) -> dict:
    """Binning de una variable categórica.

    1. Categorías con < min_pct_pob de la población se juntan en "Otros".
    2. Mientras algún grupo tenga pocos malos o haya más de max_bins grupos, se fusiona
       ese grupo con el de tasa de default más parecida.
    Los nulos son una categoría más ("Nulo").
    """
    texto = x.astype("string").fillna(ETIQUETA_NULO)
    n_total, malos_total = len(texto), int(y.sum())
    frec = texto.value_counts()
    mapa = {c: (c if frec[c] >= min_pct_pob * n_total else "Otros") for c in frec.index}

    while True:
        grupos = texto.map(mapa)
        t = pd.DataFrame({"g": grupos, "y": y}).groupby("g")["y"].agg(n="size", malos="sum")
        if len(t) <= 1:
            break
        t["tasa"] = t["malos"] / t["n"]
        malos_ok = _cumple_minimos(t, n_total, malos_total, min_pct_pob, min_pct_malos)
        if malos_ok.all() and len(t) <= max_bins:
            break
        # grupo a fusionar: el más pequeño entre los que fallan (o el más pequeño si sobran grupos)
        g = t[~malos_ok]["n"].idxmin() if (~malos_ok).any() else t["n"].idxmin()
        otros = t.drop(index=g)
        destino = (otros["tasa"] - t.loc[g, "tasa"]).abs().idxmin()
        nuevo = f"{destino} + {g}"
        mapa = {c: (nuevo if v in (g, destino) else v) for c, v in mapa.items()}

    defecto = texto.map(mapa).value_counts().idxmax()  # grupo con más préstamos, para valores no vistos
    return {"tipo": "categorica", "mapa": {str(k): str(v) for k, v in mapa.items()},
            "defecto": str(defecto)}


def ajustar_variable(x: pd.Series, y: pd.Series, tipo: str, **kwargs) -> tuple[dict, pd.DataFrame]:
    """Aprende el binning y la tabla WOE de una variable; guarda los WOE dentro del spec."""
    spec = binning_numerico(x, y, **kwargs) if tipo == "numerica" else binning_categorico(x, y, **kwargs)
    t = tabla_woe(asignar_bin(x, spec), y)
    # Bin de nulos diminuto (< 1 % de la población): su WOE con suavizado sería puro ruido
    # (p. ej. 3 préstamos sin malos darían WOE = -3). Se le asigna WOE 0 = neutral.
    if ETIQUETA_NULO in t.index and t.loc[ETIQUETA_NULO, "n"] < 0.01 * len(x):
        t.loc[ETIQUETA_NULO, ["woe", "iv_parcial"]] = 0.0
        t.loc[ETIQUETA_NULO, "suavizado"] = "neutral (bin < 1 %)"
    spec["woe"] = {str(k): float(v) for k, v in t["woe"].items()}
    spec["iv"] = iv(t)
    return spec, t


def transformar_woe(df: pd.DataFrame, specs: dict[str, dict]) -> pd.DataFrame:
    """Reemplaza cada variable por su WOE. Un bin no visto en entrenamiento recibe WOE 0
    (neutral) y se reporta en pantalla para no ocultar el problema."""
    salida = {}
    for var, spec in specs.items():
        b = asignar_bin(df[var], spec)
        no_vistos = set(b.unique()) - set(spec["woe"])
        if no_vistos:
            print(f"[aviso] {var}: bins no vistos en entrenamiento {no_vistos} -> WOE 0")
        salida[f"woe_{var}"] = b.map(spec["woe"]).fillna(0.0).astype(float)
    return pd.DataFrame(salida, index=df.index)
