"""Métricas de validación de modelos de riesgo de crédito y utilidades del scorecard.

Convención: y = 1 es default ("malo"); `pd_` es la probabilidad de default predicha.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score, roc_curve


def gini(y, pd_) -> float:
    """Gini = 2·AUC − 1. 0 = el modelo ordena al azar; 1 = separa perfecto."""
    return 2 * roc_auc_score(y, pd_) - 1


def ks(y, pd_) -> float:
    """KS = máxima distancia entre las distribuciones acumuladas de malos y buenos."""
    fpr, tpr, _ = roc_curve(y, pd_)
    return float(np.max(tpr - fpr))


def errores_estandar(X: np.ndarray, pd_: np.ndarray) -> np.ndarray:
    """Errores estándar de una regresión logística por máxima verosimilitud.

    Cov(β) = (Xᵀ W X)⁻¹ con W = diag(p(1−p)) (inversa de la información de Fisher).
    X debe incluir la columna de 1 del intercepto.
    """
    w = pd_ * (1 - pd_)
    info = X.T @ (X * w[:, None])
    return np.sqrt(np.diag(np.linalg.inv(info)))


def tabla_deciles(y, pd_, n: int = 10) -> pd.DataFrame:
    """Calibración por grupos de riesgo: PD media predicha vs tasa de default observada."""
    df = pd.DataFrame({"y": np.asarray(y), "pd": np.asarray(pd_)})
    df["grupo"] = pd.qcut(df["pd"].rank(method="first"), n, labels=range(1, n + 1))
    t = df.groupby("grupo", observed=True).agg(prestamos=("y", "size"), defaults=("y", "sum"),
                                               pd_media=("pd", "mean"))
    t["tasa_observada"] = t["defaults"] / t["prestamos"]
    return t


def parametros_score(base: float = 600, odds_base: float = 50, pdo: float = 20) -> tuple[float, float]:
    """Escala del scorecard: score = offset + factor · ln(odds buenos:malos).

    * base: puntaje asignado cuando las odds son odds_base (p. ej. 600 puntos ↔ 50:1).
    * pdo ("points to double the odds"): cada pdo puntos más, las odds de ser bueno se duplican.
    """
    factor = pdo / np.log(2)
    offset = base - factor * np.log(odds_base)
    return offset, factor
