"""Exporta los datos del proyecto a CSV limpios para Power BI (esquema estrella).

Uso (desde la raíz del proyecto):
    .venv\\Scripts\\python -m src.exportar_powerbi

Salida: powerbi/data/*.csv  (UTF-8 con BOM para que Power BI/Excel detecten la codificación,
separador coma, punto decimal, fechas ISO AAAA-MM-DD). La carpeta está en .gitignore porque
contiene datos a nivel préstamo derivados de Freddie Mac: se regenera con este script.

Tablas
------
fact_prestamos   un préstamo por fila (2023 y 2024), id sintético, segmentos, score, PD, default, EAD, EL, decisión
fact_cosechas    vintage analysis: default 90+ acumulado por cosecha trimestral y meses desde el primer pago
dim_psi          PSI 2023→2024 por variable y del score, con semáforo
psi_detalle      distribución por tramo de cada variable en 2023 y 2024 (detrás del PSI)
fact_deciles     calibración: PD media vs tasa observada por decil y año
mc_distribucion  histograma de pérdidas del Monte Carlo (independiente vs Vasicek)
mc_resumen       EL, VaR, ES y capital por escenario de cálculo (notebook 07)
curva_corte      utilidad, aprobación y default de aprobados por corte de score (500–750), cartera 2024
metricas_modelo  Gini, KS, AUC por año
monitoreo_deudores_fico  calibración por segmento (vintage × deudores × FICO): O, E, O/E, z, IC 95 % y semáforo
                         (seguimiento del drift detectado en el notebook 08: 2+ deudores con FICO < 700 en 2024)
"""
from __future__ import annotations

import json
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from scipy import stats

from src import metricas as M
from src.woe import asignar_bin

RAIZ = Path(__file__).resolve().parents[1]
PROC, MODELS = RAIZ / "data" / "processed", RAIZ / "models"
SALIDA = RAIZ / "powerbi" / "data"

# Política oficial del proyecto (notebooks 06–07)
CORTE = 580        # score mínimo para aprobar
LGD = 0.25         # LGD de diseño
MARGEN = 0.01      # margen neto anual supuesto sobre el saldo


def guardar(df: pd.DataFrame, nombre: str) -> None:
    ruta = SALIDA / f"{nombre}.csv"
    df.to_csv(ruta, index=False, encoding="utf-8-sig", date_format="%Y-%m-%d", float_format="%.10g")
    print(f"  {nombre:<16} {len(df):>7,} filas × {df.shape[1]:>2} columnas")


def semaforo(psi: float) -> str:
    return "Verde" if psi < 0.10 else ("Ámbar" if psi <= 0.25 else "Rojo")


def banda_cltv(x: pd.Series) -> pd.Series:
    return pd.cut(x, [-np.inf, 60, 80, 90, 95, np.inf],
                  labels=["1. <=60", "2. 61-80", "3. 81-90", "4. 91-95", "5. >95"]).astype(str).replace("nan", "Sin dato")


def cargar():
    abt = {a: pd.read_parquet(PROC / f"abt_{a}.parquet") for a in (2023, 2024)}
    sc = {a: pd.read_parquet(PROC / f"scores_{a}.parquet") for a in (2023, 2024)}
    for a in (2023, 2024):
        assert (abt[a]["loan_sequence_number"].to_numpy() == sc[a]["loan_sequence_number"].to_numpy()).all()
    return abt, sc


# ----------------------------------------------------------------------------- tablas
def fact_prestamos(abt, sc) -> pd.DataFrame:
    partes = []
    for a in (2023, 2024):
        d, s = abt[a], sc[a]
        fpd = pd.to_datetime(d["first_payment_date"])
        t = pd.DataFrame({
            "vintage": a,
            # Freddie Mac no publica la fecha de originación: el primer pago suele ser ~2 meses después
            "mes_primer_pago": fpd.dt.to_period("M").dt.to_timestamp(),
            "mes_originacion_aprox": (fpd - pd.DateOffset(months=2)).dt.to_period("M").dt.to_timestamp(),
            "estado": d["property_state"].astype(str),
            "fico": d["credit_score"].astype(float), "fico_banda": d["fico_banda"].fillna("Sin dato"),
            "cltv": d["cltv"].astype(float), "cltv_banda": banda_cltv(d["cltv"].astype(float)),
            "dti": d["dti"].astype(float), "dti_banda": d["dti_banda"].fillna("Sin dato"),
            "n_deudores": d["number_of_borrowers"].astype("Int64"),
            "proposito": d["proposito"].astype(str), "ocupacion": d["ocupacion"].astype(str),
            "canal": d["canal"].astype(str),
            "score": s["score"].astype(int), "pd": s["pd"].astype(float),
            "default_12m": s["default_12m"].astype(int),
            "ead": d["original_upb"].astype(float),
        })
        t["banda_score"] = (t["score"] // 10 * 10).astype(int)
        t["decil_pd"] = pd.qcut(t["pd"].rank(method="first"), 10, labels=range(1, 11)).astype(int)
        partes.append(t)
    f = pd.concat(partes, ignore_index=True)
    f.insert(0, "id_prestamo", [f"P{i:06d}" for i in range(1, len(f) + 1)])  # id sintético (sin loan_sequence_number)
    f["el"] = f["pd"] * LGD * f["ead"]
    f["aprobado"] = (f["score"] >= CORTE).astype(int)
    f["decision"] = np.where(f["aprobado"] == 1, "Aprobar", "Rechazar")
    return f


def fact_cosechas(abt) -> pd.DataFrame:
    """Default 90+ acumulado (o cierre con pérdida 02/03/09) por cosecha trimestral y edad del préstamo.
    Denominador = todos los préstamos de la cosecha (los prepagados siguen contando: tasa sobre el original)."""
    pobl = pd.concat([abt[a][["loan_sequence_number", "first_payment_date"]] for a in (2023, 2024)])
    fpd = pd.to_datetime(pobl["first_payment_date"]) - pd.DateOffset(months=2)
    pobl = pobl.assign(cosecha=fpd.dt.year.astype(str) + "-T" + fpd.dt.quarter.astype(str))
    con = duckdb.connect()
    con.register("pobl", pobl[["loan_sequence_number", "cosecha"]])
    perf = " UNION ALL ".join(
        f"SELECT loan_sequence_number, loan_age, current_loan_delinquency_status AS st, zero_balance_code AS zbc "
        f"FROM read_parquet('{(PROC / f'perf_{a}.parquet').as_posix()}')" for a in (2023, 2024))
    sql = f"""
    WITH perf AS ({perf}),
    primer_default AS (          -- primera edad con 90+ días de atraso o cierre con pérdida
        SELECT loan_sequence_number, MIN(loan_age) AS edad_default
        FROM perf
        WHERE TRY_CAST(st AS INTEGER) >= 3 OR st = 'RA' OR zbc IN ('02', '03', '09')
        GROUP BY 1),
    edad_max AS (                -- hasta qué edad se observó cada cosecha
        SELECT p.cosecha, MAX(f.loan_age) AS edad_max
        FROM perf f JOIN pobl p USING (loan_sequence_number) GROUP BY 1),
    tam AS (SELECT cosecha, COUNT(*) AS prestamos FROM pobl GROUP BY 1),
    edades AS (SELECT UNNEST(range(1, 40)) AS meses)
    SELECT t.cosecha, e.meses AS meses_desde_primer_pago, t.prestamos,
           COUNT(d.loan_sequence_number) AS defaults_acumulados,
           COUNT(d.loan_sequence_number) / t.prestamos::DOUBLE AS tasa_default_acumulada
    FROM tam t
    JOIN edad_max m USING (cosecha)
    CROSS JOIN edades e
    LEFT JOIN pobl p ON p.cosecha = t.cosecha
    LEFT JOIN primer_default d ON d.loan_sequence_number = p.loan_sequence_number AND d.edad_default <= e.meses
    WHERE e.meses <= m.edad_max AND t.prestamos >= 500      -- cosechas con tamaño suficiente
    GROUP BY 1, 2, 3
    ORDER BY 1, 2
    """
    return con.sql(sql).df()


def tablas_psi(abt, sc):
    specs = json.loads((MODELS / "bins_woe.json").read_text(encoding="utf-8"))["specs"]
    en_modelo = set(json.loads((MODELS / "modelo_pd_resumen.json").read_text(encoding="utf-8"))["variables"])
    resumen, detalle = [], []

    def comparar(nombre, b23, b24, modelo):
        p23 = b23.value_counts(normalize=True)
        p24 = b24.value_counts(normalize=True)
        tramos = sorted(set(p23.index) | set(p24.index), key=str)
        e = np.array([p23.get(t, 0.0) for t in tramos]).clip(1e-4)
        a = np.array([p24.get(t, 0.0) for t in tramos]).clip(1e-4)
        contrib = (a - e) * np.log(a / e)
        psi = float(contrib.sum())
        resumen.append({"variable": nombre, "en_modelo": modelo, "psi": psi, "semaforo": semaforo(psi)})
        for t, x, y_, c in zip(tramos, e, a, contrib):
            detalle.append({"variable": nombre, "tramo": str(t), "pct_2023": x, "pct_2024": y_, "contribucion_psi": c})

    for var, spec in specs.items():
        comparar(var, asignar_bin(abt[2023][var], spec), asignar_bin(abt[2024][var], spec), int(var in en_modelo))
    # PSI del score: deciles definidos con 2023
    cortes = np.unique(np.quantile(sc[2023]["score"], np.linspace(0, 1, 11)[1:-1]))
    rotulo = lambda s: pd.Series(np.searchsorted(cortes, s, side="right")).map(lambda k: f"{k + 1:02d}")  # noqa: E731
    comparar("SCORE", rotulo(sc[2023]["score"]), rotulo(sc[2024]["score"]), 1)
    r = pd.DataFrame(resumen).sort_values("psi", ascending=False)
    return r, pd.DataFrame(detalle)


def fact_deciles(sc) -> pd.DataFrame:
    partes = []
    for a in (2023, 2024):
        t = M.tabla_deciles(sc[a]["default_12m"], sc[a]["pd"]).reset_index()
        t.insert(0, "vintage", a)
        partes.append(t.rename(columns={"grupo": "decil"}))
    t = pd.concat(partes, ignore_index=True)
    t["decil"] = t["decil"].astype(int)
    return t


def tablas_mc():
    esc = pd.read_csv(PROC / "mc_perdidas_escenarios.csv")
    bordes = np.linspace(0, esc[["perdida_vasicek", "perdida_independiente"]].max().max(), 121)
    filas = []
    for modelo, col in (("Independiente (rho = 0)", "perdida_independiente"), ("Vasicek (rho = 0.15)", "perdida_vasicek")):
        frec, _ = np.histogram(esc[col], bins=bordes)
        for i, f in enumerate(frec):
            filas.append({"modelo": modelo, "bin": i + 1, "perdida_desde": bordes[i], "perdida_hasta": bordes[i + 1],
                          "perdida_centro_musd": (bordes[i] + bordes[i + 1]) / 2 / 1e6, "escenarios": int(f),
                          "pct_escenarios": f / len(esc)})
    dist = pd.DataFrame(filas)
    res = pd.read_csv(PROC / "mc_resumen.csv")
    res["escenario"] = res["escenario"].str.replace("ρ", "rho", regex=False)
    res.columns = [c.replace("%", "pct_").replace(".", "_") for c in res.columns]
    return dist, res


def curva_corte(abt, sc) -> pd.DataFrame:
    d = pd.DataFrame({"score": sc[2024]["score"].to_numpy(), "pd": sc[2024]["pd"].to_numpy(),
                      "y": sc[2024]["default_12m"].to_numpy(), "ead": abt[2024]["original_upb"].astype(float).to_numpy()})
    filas = []
    for c in range(500, 751):
        ap = d[d["score"] >= c]
        el = float((ap["pd"] * LGD * ap["ead"]).sum())
        ingreso = float(((1 - ap["pd"]) * MARGEN * ap["ead"]).sum())
        filas.append({"corte": c, "aprobados": len(ap), "tasa_aprobacion": len(ap) / len(d),
                      "tasa_default_aprobados": ap["y"].mean() if len(ap) else 0.0,
                      "el": el, "ingreso": ingreso, "utilidad": ingreso - el, "es_corte_oficial": int(c == CORTE)})
    t = pd.DataFrame(filas)
    t["es_optimo"] = (t["utilidad"] == t["utilidad"].max()).astype(int)
    return t


def metricas_modelo() -> pd.DataFrame:
    r = json.loads((MODELS / "modelo_pd_resumen.json").read_text(encoding="utf-8"))
    t = pd.DataFrame(r["metricas"])
    t.insert(0, "vintage", [2023, 2024])
    t["psi_score_2023_2024"] = r["psi_score"]
    return t.rename(columns={"Gini_IC95_inf": "gini_ic95_inf", "Gini_IC95_sup": "gini_ic95_sup"})


def monitoreo_deudores_fico(abt, sc) -> pd.DataFrame:
    """Calibración por segmento: O (defaults observados) vs E (= Σ PD) por vintage × deudores × FICO.
    z = (O − E) / sqrt(Σ PD(1 − PD)); IC 95 % de O/E con el intervalo exacto de Poisson (Garwood) para O.
    Semáforo: verde |z| < 2, ámbar 2 ≤ |z| ≤ 3, rojo |z| > 3."""
    filas = []
    for a in (2023, 2024):
        d = pd.DataFrame({"pd": sc[a]["pd"].to_numpy(), "y": sc[a]["default_12m"].to_numpy(),
                          "deudores": np.where(abt[a]["number_of_borrowers"].to_numpy() > 1, "2+", "1"),
                          "fico_grupo": np.where(abt[a]["credit_score"].astype(float).to_numpy() < 700, "<700", ">=700")})
        # FICO faltante (NaN) cae en ">=700" con np.where; se separa explícitamente
        d.loc[abt[a]["credit_score"].isna().to_numpy(), "fico_grupo"] = "Sin dato"
        for (deu, fic), g in d.groupby(["deudores", "fico_grupo"]):
            o, e = int(g["y"].sum()), float(g["pd"].sum())
            z = (o - e) / np.sqrt(float((g["pd"] * (1 - g["pd"])).sum()))
            lo = stats.chi2.ppf(0.025, 2 * o) / 2 if o > 0 else 0.0
            hi = stats.chi2.ppf(0.975, 2 * o + 2) / 2
            filas.append({"vintage": a, "deudores": deu, "fico_grupo": fic, "segmento": f"{deu} deudores · FICO {fic}",
                          "n": len(g), "O": o, "E": e, "O_E": o / e, "O_E_ic95_inf": lo / e, "O_E_ic95_sup": hi / e,
                          "z": z, "semaforo": "Verde" if abs(z) < 2 else ("Ámbar" if abs(z) <= 3 else "Rojo")})
    return pd.DataFrame(filas)


def main():
    SALIDA.mkdir(parents=True, exist_ok=True)
    abt, sc = cargar()
    print("Exportando a", SALIDA)
    guardar(fact_prestamos(abt, sc), "fact_prestamos")
    guardar(fact_cosechas(abt), "fact_cosechas")
    psi, psi_det = tablas_psi(abt, sc)
    guardar(psi, "dim_psi")
    guardar(psi_det, "psi_detalle")
    guardar(fact_deciles(sc), "fact_deciles")
    dist, res = tablas_mc()
    guardar(dist, "mc_distribucion")
    guardar(res, "mc_resumen")
    guardar(curva_corte(abt, sc), "curva_corte")
    guardar(metricas_modelo(), "metricas_modelo")
    guardar(monitoreo_deudores_fico(abt, sc), "monitoreo_deudores_fico")


if __name__ == "__main__":
    main()
