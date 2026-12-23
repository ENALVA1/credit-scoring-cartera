"""Conversión de una regresión logística sobre WOE a un scorecard en puntos.

Modelo:   logit(PD) = α + Σ_j β_j · WOE_j          (PD = probabilidad de default)
Odds:     ln(odds buenos:malos) = −logit(PD)
Score:    score = Offset + Factor · ln(odds)        con Factor = PDO / ln 2
                                                        Offset = base − Factor · ln(odds_base)
Puntos de la variable j en el tramo k (el intercepto se reparte entre las n variables):
          puntos_jk = Offset/n − Factor · (α/n + β_j · WOE_jk)
Así, el score de un cliente es la SUMA de los puntos de sus tramos.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.woe import asignar_bin


def construir_scorecard(specs: dict, variables: list[str], coef: dict[str, float],
                        intercepto: float, offset: float, factor: float) -> pd.DataFrame:
    """Tabla de puntos por variable y tramo (redondeados a entero, como en la práctica)."""
    n = len(variables)
    filas = []
    for var in variables:
        for tramo, woe in specs[var]["woe"].items():
            puntos = offset / n - factor * (intercepto / n + coef[var] * woe)
            filas.append({"variable": var, "tramo": tramo, "woe": woe, "beta": coef[var],
                          "puntos_exactos": puntos, "puntos": int(round(puntos))})
    return pd.DataFrame(filas)


def puntuar(df: pd.DataFrame, specs: dict, tabla: pd.DataFrame,
            intercepto: float, offset: float, factor: float) -> pd.Series:
    """Score entero de cada préstamo = suma de los puntos de sus tramos.
    Un tramo no visto en entrenamiento recibe los puntos de WOE 0 (neutral)."""
    n = tabla["variable"].nunique()
    neutro = int(round(offset / n - factor * intercepto / n))
    total = pd.Series(0, index=df.index, dtype=int)
    for var, sub in tabla.groupby("variable", sort=False):
        mapa = dict(zip(sub["tramo"], sub["puntos"]))
        total += asignar_bin(df[var], specs[var]).map(mapa).fillna(neutro).astype(int)
    return total


def score_a_pd(score, offset: float, factor: float):
    """PD implícita en un score: odds = exp((score − Offset)/Factor); PD = 1/(1 + odds)."""
    odds = np.exp((np.asarray(score, dtype=float) - offset) / factor)
    return 1 / (1 + odds)
