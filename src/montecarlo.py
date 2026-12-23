"""Simulación Monte Carlo de pérdidas de cartera con el modelo de un factor (Vasicek).

Modelo (el mismo que usa Basilea II/III para el capital IRB):
    A_i = sqrt(rho) · Z + sqrt(1 − rho) · e_i          Z, e_i ~ N(0, 1) independientes
    el préstamo i entra en default si A_i < Φ⁻¹(PD_i)

* Z es el factor SISTÉMICO (la economía: común a todos los préstamos).
* e_i es el ruido IDIOSINCRÁTICO (lo propio de cada deudor).
* rho es la correlación de activos: cuánto pesa la economía en cada deudor.

Condicionado a un escenario Z, los defaults son independientes con probabilidad
    p_i(Z) = Φ( (Φ⁻¹(PD_i) − sqrt(rho)·Z) / sqrt(1 − rho) )
Pérdida del escenario:  L = Σ_i D_i · LGD_i · EAD_i
"""
from __future__ import annotations

import numpy as np
from scipy import special, stats

# --------------------------------------------------------------------------- LGD


def ajustar_lgd_mixta(lgd: np.ndarray) -> dict:
    """LGD como mezcla: probabilidad p0 de pérdida cero + Beta(a, b) para las pérdidas positivas.
    La Beta se ajusta por método de momentos (media y varianza de los casos positivos)."""
    lgd = np.clip(np.asarray(lgd, dtype=float), 0, 1)
    pos = lgd[lgd > 0]
    p0 = 1 - len(pos) / len(lgd)
    m, v = pos.mean(), pos.var(ddof=1)
    comun = m * (1 - m) / v - 1          # requiere v < m(1 − m)
    return {"p0": float(p0), "a": float(m * comun), "b": float((1 - m) * comun),
            "media_total": float((1 - p0) * m), "n": int(len(lgd))}


def muestreador_lgd(params: dict | float):
    """Devuelve una función rng, n -> n valores de LGD. Un número = LGD fija."""
    if isinstance(params, (int, float)):
        valor = float(params)
        return lambda rng, n: np.full(n, valor)

    def muestrear(rng, n):
        cero = rng.random(n) < params["p0"]
        return np.where(cero, 0.0, rng.beta(params["a"], params["b"], n))
    return muestrear


# --------------------------------------------------------------------------- simulación


def simular_perdidas(pd_: np.ndarray, ead: np.ndarray, rho: float, n_escenarios: int,
                     lgd=0.3, semilla: int = 42, bloque: int = 250) -> dict:
    """Simula n_escenarios de pérdida de cartera a 1 año.

    Devuelve la pérdida por escenario, el factor Z y el número de defaults.
    Trabaja por bloques de escenarios para no saturar la memoria
    (bloque × n_préstamos números aleatorios a la vez).
    """
    rng = np.random.default_rng(semilla)
    pd_ = np.clip(np.asarray(pd_, dtype=float), 1e-10, 1 - 1e-10)
    ead = np.asarray(ead, dtype=float)
    umbral = stats.norm.ppf(pd_)                       # Φ⁻¹(PD_i)
    sorteo_lgd = muestreador_lgd(lgd)
    perdidas = np.empty(n_escenarios)
    n_def = np.empty(n_escenarios, dtype=int)
    Z = rng.standard_normal(n_escenarios)
    for ini in range(0, n_escenarios, bloque):
        z = Z[ini:ini + bloque]
        # PD condicional de cada préstamo en cada escenario del bloque
        p_cond = special.ndtr(  # ndtr = Φ (más rápido que stats.norm.cdf)
(umbral[None, :] - np.sqrt(rho) * z[:, None]) / np.sqrt(1 - rho))
        default = rng.random(p_cond.shape) < p_cond
        esc, prest = np.nonzero(default)
        lgd_i = sorteo_lgd(rng, len(prest))            # LGD propia de cada default
        perdidas[ini:ini + len(z)] = np.bincount(esc, weights=lgd_i * ead[prest], minlength=len(z))
        n_def[ini:ini + len(z)] = np.bincount(esc, minlength=len(z))
    return {"perdidas": perdidas, "Z": Z, "n_defaults": n_def}


def metricas_riesgo(perdidas: np.ndarray, ead_total: float) -> dict:
    """EL, desviación, VaR, Expected Shortfall y capital económico (= VaR99.9 − EL)."""
    el = perdidas.mean()
    var99, var999 = np.quantile(perdidas, [0.99, 0.999])
    es999 = perdidas[perdidas >= var999].mean()
    res = {"EL": el, "desv_std": perdidas.std(ddof=1), "VaR_99": var99, "VaR_99.9": var999,
           "ES_99.9": es999, "capital_economico": var999 - el}
    res.update({f"{k}_%EAD": 100 * v / ead_total for k, v in list(res.items())})
    return res


# --------------------------------------------------------------------------- fórmula analítica


def capital_irb(pd_, ead, lgd: float, rho: float, q: float = 0.999) -> float:
    """Capital de Basilea IRB (modelo ASRF, sin ajuste por vencimiento):
        K_i = LGD · [ Φ( (Φ⁻¹(PD_i) + sqrt(rho)·Φ⁻¹(q)) / sqrt(1 − rho) ) − PD_i ]
    Es el límite analítico del Monte Carlo para una cartera infinitamente granular
    con LGD fija: la pérdida inesperada al percentil q."""
    pd_ = np.clip(np.asarray(pd_, dtype=float), 1e-10, 1 - 1e-10)
    pd_estres = stats.norm.cdf((stats.norm.ppf(pd_) + np.sqrt(rho) * stats.norm.ppf(q)) / np.sqrt(1 - rho))
    return float(np.sum(np.asarray(ead) * lgd * (pd_estres - pd_)))
