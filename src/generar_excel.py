"""Genera excel/scorecard_comite.xlsx: el scorecard de PD como libro de Excel con FÓRMULAS VIVAS.

Uso (desde la raíz del proyecto):
    .venv\\Scripts\\python -m src.generar_excel

Lee:  models/scorecard.csv, models/modelo_pd_resumen.json, models/bins_woe.json,
      data/processed/scores_2024.parquet, data/processed/abt_2024.parquet
Hojas: Instrucciones · Parametros · Tabla_Puntos · Evaluar_Cliente · Sensibilidad · Validacion

Todo lo que el usuario puede cambiar (PDO, corte, LGD, margen, datos del cliente) es una celda de
entrada; el resto son fórmulas que se recalculan solas. Solo se usan funciones de Excel 2007+
(INDEX, MATCH, COUNTIF, SUMIFS, EXP, LN) para que funcione en cualquier Excel moderno.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import LineChart, Reference
from openpyxl.comments import Comment
from openpyxl.formatting.rule import CellIsRule, ColorScaleRule, FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Protection, Side
from openpyxl.utils import get_column_letter
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation

RAIZ = Path(__file__).resolve().parents[1]
SALIDA = RAIZ / "excel" / "scorecard_comite.xlsx"

# ----------------------------------------------------------------------------- estilos
FUENTE = "Arial"
F_NORMAL = Font(name=FUENTE, size=10)
F_NEGRITA = Font(name=FUENTE, size=10, bold=True)
F_TITULO = Font(name=FUENTE, size=14, bold=True, color="191919")
F_SUBT = Font(name=FUENTE, size=11, bold=True, color="257DE0")
F_INPUT = Font(name=FUENTE, size=10, color="0000FF", bold=True)      # azul = dato de entrada
F_NOTA = Font(name=FUENTE, size=9, italic=True, color="666666")
F_ENCAB = Font(name=FUENTE, size=10, bold=True, color="FFFFFF")
FILL_INPUT = PatternFill("solid", fgColor="FFFF00")                   # amarillo = editable
FILL_ENCAB = PatternFill("solid", fgColor="257DE0")
FILL_RESULT = PatternFill("solid", fgColor="EAF2FC")
# Rellenos de formato condicional: Excel usa el color de FONDO (bgColor) en los formatos diferenciales
FILL_VERDE = PatternFill("solid", fgColor="C6EFCE", bgColor="C6EFCE")
FILL_ROJO = PatternFill("solid", fgColor="FFC7CE", bgColor="FFC7CE")
BORDE = Border(*(Side(style="thin", color="D9D9D9"),) * 4)
CENTRO = Alignment(horizontal="center", vertical="center")
AJUSTE = Alignment(wrap_text=True, vertical="top")

FMT_PCT2 = "0.00%"
FMT_PCT1 = "0.0%"
FMT_USD = '"$"#,##0;("$"#,##0);"-"'
FMT_MUSD = '"$"#,##0.00,,"M";("$"#,##0.00,,"M");"-"'
FMT_INT = "#,##0"

NOMBRES = {"credit_score": "FICO", "cltv": "CLTV", "dti": "DTI", "varios_deudores": "Deudores"}


def nombre_def(wb, nombre: str, hoja: str, rango: str) -> None:
    """Crea un rango con nombre (named range) a nivel de libro."""
    wb.defined_names[nombre] = DefinedName(nombre, attr_text=f"'{hoja}'!{rango}")


def encabezado(ws, fila: int, col: int, textos: list[str], ancho: dict | None = None) -> None:
    for j, t in enumerate(textos):
        c = ws.cell(fila, col + j, t)
        c.font, c.fill, c.alignment, c.border = F_ENCAB, FILL_ENCAB, CENTRO, BORDE


def entrada(c, valor, fmt: str | None = None) -> None:
    """Celda de entrada: azul sobre amarillo y desbloqueada (editable con la hoja protegida)."""
    c.value = valor
    c.font, c.fill, c.border = F_INPUT, FILL_INPUT, BORDE
    c.protection = Protection(locked=False)
    if fmt:
        c.number_format = fmt


def fijar_fuente(ws) -> None:
    """Arial en todas las celdas sin fuente propia."""
    for fila in ws.iter_rows():
        for c in fila:
            if c.font is None or c.font.name != FUENTE:
                c.font = Font(name=FUENTE, size=c.font.size if c.font else 10, bold=c.font.bold if c.font else False)


# ----------------------------------------------------------------------------- datos
def cargar():
    tabla = pd.read_csv(RAIZ / "models" / "scorecard.csv")
    resumen = json.loads((RAIZ / "models" / "modelo_pd_resumen.json").read_text(encoding="utf-8"))
    specs = json.loads((RAIZ / "models" / "bins_woe.json").read_text(encoding="utf-8"))["specs"]
    sc = pd.read_parquet(RAIZ / "data" / "processed" / "scores_2024.parquet")
    abt = pd.read_parquet(RAIZ / "data" / "processed" / "abt_2024.parquet")
    assert (sc["loan_sequence_number"].to_numpy() == abt["loan_sequence_number"].to_numpy()).all()
    cartera = pd.DataFrame({
        "fico": abt["credit_score"].astype(float), "cltv": abt["cltv"].astype(float),
        "dti": abt["dti"].astype(float), "n_deudores": abt["number_of_borrowers"].astype(float),
        "ead": abt["original_upb"].astype(float), "pd": sc["pd"].to_numpy(),
        "score": sc["score"].to_numpy(), "default": sc["default_12m"].to_numpy()})
    return tabla, resumen, specs, cartera


# ----------------------------------------------------------------------------- hojas
def hoja_parametros(wb, resumen):
    ws = wb.create_sheet("Parametros")
    ws["A1"], ws["A1"].font = "Parámetros del scorecard", F_TITULO
    ws["A2"] = "Celdas amarillas = editables. El resto son fórmulas o constantes del modelo (no tocar)."
    ws["A2"].font = F_NOTA
    esc = resumen["escala"]
    filas = [
        # nombre visible, nombre de rango, valor/fórmula, formato, editable, nota
        ("Escala", None, None, None, False, None),
        ("PDO (puntos para duplicar las odds)", "PDO", esc["pdo"], "0", True,
         "Cada 20 puntos más, las odds buenos:malos se duplican."),
        ("Score de referencia", "ScoreBase", esc["score_base"], "0", True, "Score que corresponde a las odds de referencia."),
        ("Odds de referencia (buenos:malos)", "OddsBase", esc["odds_base"], "0", True, "600 puntos = 50 buenos por cada malo."),
        ("Factor = PDO / ln(2)", "Factor", "=PDO/LN(2)", "0.0000", False, None),
        ("Offset = Score ref. − Factor · ln(odds ref.)", "Offset", "=ScoreBase-Factor*LN(OddsBase)", "0.0000", False, None),
        ("Modelo (regresión logística sobre WOE)", None, None, None, False, None),
        ("Intercepto α", "Intercepto", resumen["intercepto"], "0.000000", False,
         "Estimado en Python (notebook 05) con la cosecha 2023. Constante del modelo."),
        ("Número de variables n", "NVars", len(resumen["variables"]), "0", False, None),
        ("Puntos neutrales (WOE = 0, dato faltante)", "PuntosNeutros", "=ROUND(Offset/NVars-Factor*Intercepto/NVars,0)", "0",
         False, "Puntos que recibe una variable sin dato (WOE 0)."),
        ("Política de crédito", None, None, None, False, None),
        ("Corte: score mínimo para aprobar", "Corte", 580, "0", True,
         "Corte oficial: óptimo económico con la LGD de diseño de 25 % y margen 1 % (cartera 2024). "
         "Con la LGD preliminar de 18 % del notebook 06 salía 572."),
        ("LGD de diseño", "LGD", 0.25, FMT_PCT1, True,
         "Notebook 07: LGD empírica 18 % (39 casos) llevada a 25 % por prudencia (downturn)."),
        ("Margen neto anual sobre el saldo", "Margen", 0.01, FMT_PCT2, True,
         "Supuesto simplificado del notebook 06 (sensibilidad 0.5–1.5 %)."),
    ]
    fila = 4
    for texto, nombre, valor, fmt, editable, nota in filas:
        if nombre is None:
            ws.cell(fila, 1, texto).font = F_SUBT
            fila += 1
            continue
        ws.cell(fila, 1, texto).font = F_NORMAL
        c = ws.cell(fila, 2)
        if editable:
            entrada(c, valor, fmt)
        else:
            c.value, c.number_format, c.border = valor, fmt, BORDE
            c.font = F_NORMAL
        ws.cell(fila, 3, nombre).font = F_NOTA
        if nota:
            ws.cell(fila, 4, nota).font = F_NOTA
        nombre_def(wb, nombre, "Parametros", f"$B${fila}")
        fila += 1
    ws.column_dimensions["A"].width = 44
    ws.column_dimensions["B"].width = 14
    ws.column_dimensions["C"].width = 14
    ws.column_dimensions["D"].width = 80
    ws.protection.sheet = True
    return ws


def etiqueta(var, tramo, spec, k, nb):
    if tramo == "Nulo":
        return "Sin dato"
    if spec["tipo"] == "categorica":
        return "2 o más deudores" if tramo == "True" else "1 deudor"
    cortes = spec["cortes"]
    if k == 0:
        return f"≤ {cortes[0]:g}"
    if k == nb - 1:
        return f"> {cortes[-1]:g}"
    return f"> {cortes[k - 1]:g} y ≤ {cortes[k]:g}"


def hoja_tabla(wb, tabla, specs, resumen):
    """Tabla de puntos: WOE y β fijos del modelo; los puntos se calculan con fórmula."""
    ws = wb.create_sheet("Tabla_Puntos")
    ws["A1"], ws["A1"].font = "Tabla de puntos del scorecard", F_TITULO
    ws["A2"] = ("Puntos = ROUND( Offset/n − Factor · (α/n + β · WOE) ). Un cliente suma los puntos de sus 4 tramos. "
                "Límite inferior excluido, superior incluido: (inferior, superior].")
    ws["A2"].font = F_NOTA
    cols = ["Variable", "Tramo", "Límite inferior (excl.)", "Límite superior (incl.)", "WOE", "β (coeficiente)",
            "Puntos exactos", "Puntos"]
    encabezado(ws, 4, 1, cols)
    fila = 5
    rangos = {}
    for var in resumen["variables"]:
        spec = specs[var]
        sub = tabla[tabla["variable"] == var]
        normales = sub[sub["tramo"] != "Nulo"]
        nb = len(normales)
        ini = fila
        for k, (_, r) in enumerate(normales.iterrows()):
            ws.cell(fila, 1, NOMBRES[var])
            ws.cell(fila, 2, etiqueta(var, r["tramo"], spec, k, nb))
            if spec["tipo"] == "numerica":
                ws.cell(fila, 3, spec["cortes"][k - 1] if k > 0 else None)
                ws.cell(fila, 4, spec["cortes"][k] if k < nb - 1 else None)
            else:
                ws.cell(fila, 3, "n.º deudores ≥ 2" if r["tramo"] == "True" else "n.º deudores = 1")
            ws.cell(fila, 5, float(r["woe"])).number_format = "0.0000"
            ws.cell(fila, 6, float(r["beta"])).number_format = "0.0000"
            ws.cell(fila, 7, f"=Offset/NVars-Factor*(Intercepto/NVars+F{fila}*E{fila})").number_format = "0.00"
            ws.cell(fila, 8, f"=ROUND(G{fila},0)").number_format = "0"
            fila += 1
        fin = fila - 1
        rangos[var] = {"ini": ini, "fin": fin}
        nulo = sub[sub["tramo"] == "Nulo"]
        if len(nulo):
            ws.cell(fila, 1, NOMBRES[var])
            ws.cell(fila, 2, "Sin dato")
            ws.cell(fila, 5, 0.0).number_format = "0.0000"
            ws.cell(fila, 6, float(nulo["beta"].iloc[0])).number_format = "0.0000"
            ws.cell(fila, 7, f"=Offset/NVars-Factor*(Intercepto/NVars+F{fila}*E{fila})").number_format = "0.00"
            ws.cell(fila, 8, f"=ROUND(G{fila},0)").number_format = "0"
            fila += 1
        # Rangos con nombre por variable: puntos de los tramos, etiquetas y cortes (límites superiores)
        n = NOMBRES[var]
        nombre_def(wb, f"Puntos_{n}", "Tabla_Puntos", f"$H${ini}:$H${fin}")
        nombre_def(wb, f"Tramos_{n}", "Tabla_Puntos", f"$B${ini}:$B${fin}")
        if spec["tipo"] == "numerica":
            nombre_def(wb, f"Cortes_{n}", "Tabla_Puntos", f"$D${ini}:$D${fin - 1}")
        fila += 1  # fila en blanco entre variables
    for fila_c in ws.iter_rows(min_row=5, max_row=fila, max_col=8):
        for c in fila_c:
            c.border = BORDE
            if c.font is None or not c.font.bold:
                c.font = F_NORMAL
    for col, w in zip("ABCDEFGH", (12, 22, 20, 20, 10, 14, 14, 9)):
        ws.column_dimensions[col].width = w
    ws.cell(fila + 1, 1, "WOE y β vienen del modelo entrenado en Python (notebooks 04–05, cosecha 2023). "
                         "Cambiar PDO u Offset en Parametros re-escala todos los puntos.").font = F_NOTA
    ws.protection.sheet = True
    return rangos


def f_puntos(var: str, celda: str) -> str:
    """Fórmula de los puntos de una variable para el valor en `celda`.
    Tramo = 1 + cuántos cortes son ESTRICTAMENTE menores que el valor (porque el tramo es (inf, sup])."""
    n = NOMBRES[var]
    if var == "varios_deudores":
        return f'=IF({celda}="",PuntosNeutros,INDEX(Puntos_{n},IF({celda}>1,2,1)))'
    return f'=IF({celda}="",PuntosNeutros,INDEX(Puntos_{n},COUNTIF(Cortes_{n},"<"&{celda})+1))'


def f_tramo(var: str, celda: str) -> str:
    n = NOMBRES[var]
    if var == "varios_deudores":
        return f'=IF({celda}="","Sin dato",INDEX(Tramos_{n},IF({celda}>1,2,1)))'
    return f'=IF({celda}="","Sin dato",INDEX(Tramos_{n},COUNTIF(Cortes_{n},"<"&{celda})+1))'


def hoja_cliente(wb, resumen):
    ws = wb.create_sheet("Evaluar_Cliente")
    ws["A1"], ws["A1"].font = "Evaluar un cliente", F_TITULO
    ws["A2"] = "Escribe los datos en las celdas amarillas. Todo lo demás se calcula solo."
    ws["A2"].font = F_NOTA

    ws["A4"], ws["A4"].font = "Datos de la solicitud", F_SUBT
    entradas = [  # etiqueta, valor ejemplo, formato, validación (tipo, min, max), ayuda
        ("FICO (puntaje de crédito)", 745, "0", ("whole", 300, 850), "Puntaje de buró del deudor principal, entre 300 y 850."),
        ("CLTV (%)", 85, "0", ("decimal", 1, 200), "Préstamo total / valor de la vivienda, en %. Ej.: 85 = 85 %."),
        ("DTI (%)", 38, "0", ("decimal", 0, 65), "Pagos de deudas mensuales / ingreso mensual, en %."),
        ("Número de deudores", 1, "0", ("whole", 1, 10), "Personas que firman el préstamo (1, 2, ...)."),
        ("Monto del préstamo (USD)", 350000, FMT_USD, ("decimal", 1000, 5000000), "Saldo original solicitado (EAD)."),
    ]
    for i, (txt, val, fmt, (tipo, mn, mx), ayuda) in enumerate(entradas):
        f = 5 + i
        ws.cell(f, 1, txt).font = F_NORMAL
        entrada(ws.cell(f, 2), val, fmt)
        dv = DataValidation(type=tipo, operator="between", formula1=str(mn), formula2=str(mx), allow_blank=True,
                            showInputMessage=True, showErrorMessage=True, promptTitle=txt[:32], prompt=ayuda,
                            errorTitle="Valor fuera de rango", error=f"Debe estar entre {mn} y {mx}.")
        ws.add_data_validation(dv)
        dv.add(ws.cell(f, 2))
        ws.cell(f, 3, ayuda).font = F_NOTA
    ws["C10"] = "Ejemplo precargado: un cliente típico. Deja FICO o DTI en blanco para simular un dato faltante."
    ws["C10"].font = F_NOTA

    ws["A12"], ws["A12"].font = "Puntos por variable", F_SUBT
    encabezado(ws, 13, 1, ["Variable", "Valor", "Tramo", "Puntos", "Máximo posible", "Puntos perdidos"])
    vars_ = [("credit_score", "B5"), ("cltv", "B6"), ("dti", "B7"), ("varios_deudores", "B8")]
    for i, (var, celda) in enumerate(vars_):
        f = 14 + i
        ws.cell(f, 1, NOMBRES[var])
        ws.cell(f, 2, f"={celda}").number_format = "0"
        ws.cell(f, 3, f_tramo(var, celda))
        ws.cell(f, 4, f_puntos(var, celda)).number_format = "0"
        ws.cell(f, 5, f"=MAX(Puntos_{NOMBRES[var]})").number_format = "0"
        ws.cell(f, 6, f"=E{f}-D{f}").number_format = "0"
        for c in range(1, 7):
            ws.cell(f, c).border = BORDE
            ws.cell(f, c).font = F_NORMAL

    ws["A19"], ws["A19"].font = "Resultado", F_SUBT
    res = [
        ("Score total", "=SUM(D14:D17)", "0", "Suma de los puntos de las 4 variables."),
        ("Odds buenos : malos", "=EXP((B20-Offset)/Factor)", "#,##0.0", "odds = exp((score − Offset) / Factor)."),
        ("Probabilidad de default a 12 meses (PD)", "=1/(1+B21)", FMT_PCT2, "PD = 1 / (1 + odds)."),
        ("Decisión", '=IF(B20>=Corte,"APROBAR","RECHAZAR")', None, "APROBAR si el score ≥ corte (hoja Parametros)."),
        ("Pérdida esperada 12m (EL)", "=B22*LGD*B9", FMT_USD, "EL = PD × LGD × monto."),
        ("Ingreso esperado 12m", "=(1-B22)*Margen*B9", FMT_USD,
         "Margen × monto, solo si no cae en default: (1 − PD) × margen × monto (igual que el notebook 06)."),
        ("Utilidad esperada 12m", "=B25-B24", FMT_USD, "Ingreso esperado − EL."),
        ("PD de equilibrio (utilidad = 0)", "=Margen/(Margen+LGD)", FMT_PCT2,
         "Aprobar conviene si PD < margen / (margen + LGD)."),
    ]
    for i, (txt, formula, fmt, nota) in enumerate(res):
        f = 20 + i
        ws.cell(f, 1, txt).font = F_NEGRITA
        c = ws.cell(f, 2, formula)
        c.font, c.fill, c.border, c.alignment = F_NEGRITA, FILL_RESULT, BORDE, CENTRO
        if fmt:
            c.number_format = fmt
        ws.cell(f, 3, nota).font = F_NOTA
    ws["A29"], ws["A29"].font = "Explicación", F_SUBT
    ws["A30"] = ('="La variable que más puntos le restó es "&INDEX(A14:A17,MATCH(MAX(F14:F17),F14:F17,0))'
                 '&" (tramo "&INDEX(C14:C17,MATCH(MAX(F14:F17),F14:F17,0))&", "&MAX(F14:F17)'
                 '&" puntos por debajo de su mejor tramo). "&IF(B20>=Corte,"Supera el corte por "&(B20-Corte)&" puntos.",'
                 '"Le faltan "&(Corte-B20)&" puntos para el corte.")')
    ws["A30"].font = F_NORMAL
    ws.merge_cells("A30:F31")
    ws["A30"].alignment = AJUSTE

    ws.conditional_formatting.add("B23", CellIsRule(operator="equal", formula=['"APROBAR"'], fill=FILL_VERDE,
                                                    font=Font(name=FUENTE, bold=True, color="006100")))
    ws.conditional_formatting.add("B23", CellIsRule(operator="equal", formula=['"RECHAZAR"'], fill=FILL_ROJO,
                                                    font=Font(name=FUENTE, bold=True, color="9C0006")))
    ws.conditional_formatting.add("B26", CellIsRule(operator="lessThan", formula=["0"], fill=FILL_ROJO))
    ws.conditional_formatting.add("B26", CellIsRule(operator="greaterThanOrEqual", formula=["0"], fill=FILL_VERDE))
    ws.conditional_formatting.add("F14:F17", FormulaRule(formula=["AND(F14=MAX($F$14:$F$17),F14>0)"],
                                                         fill=FILL_ROJO))
    for col, w in zip("ABCDEF", (40, 16, 26, 10, 16, 16)):
        ws.column_dimensions[col].width = w
    ws.column_dimensions["C"].width = 60
    ws.protection.sheet = True
    return ws


def hoja_sensibilidad(wb, cartera):
    ws = wb.create_sheet("Sensibilidad")
    ws["A1"], ws["A1"].font = "Sensibilidad (what-if)", F_TITULO

    # ---- 1) Grilla FICO × CLTV
    ws["A3"], ws["A3"].font = "1) Score y PD según FICO y CLTV", F_SUBT
    ws["A4"] = "DTI fijo (%)"
    entrada(ws["B4"], 38, "0")
    ws["A5"] = "Número de deudores"
    entrada(ws["B5"], 1, "0")
    ws["C4"] = "Cambia el DTI o los deudores y las dos tablas se recalculan. Filas = FICO, columnas = CLTV (%)."
    ws["C4"].font = F_NOTA
    ficos = list(range(620, 821, 20))
    cltvs = [60, 75, 80, 85, 90, 95, 97, 100]
    pts_fijos = (f'(INDEX(Puntos_DTI,COUNTIF(Cortes_DTI,"<"&$B$4)+1)'
                 f'+INDEX(Puntos_Deudores,IF($B$5>1,2,1)))')
    # Tabla de score
    f0 = 7
    ws.cell(f0, 1, "SCORE").font = F_NEGRITA
    encabezado(ws, f0, 2, [f"CLTV {c}" for c in cltvs])
    for i, fico in enumerate(ficos):
        f = f0 + 1 + i
        c = ws.cell(f, 1, fico)
        c.font, c.number_format = F_NEGRITA, '"FICO "0'
        for j, cl in enumerate(cltvs):
            col = get_column_letter(2 + j)
            ws.cell(f0 - 1, 2 + j, cl)  # valor numérico del CLTV (fila oculta de apoyo)
            ws.cell(f, 2 + j, f'=INDEX(Puntos_FICO,COUNTIF(Cortes_FICO,"<"&$A{f})+1)'
                              f'+INDEX(Puntos_CLTV,COUNTIF(Cortes_CLTV,"<"&{col}${f0 - 1})+1)+{pts_fijos}')
            ws.cell(f, 2 + j).number_format = "0"
            ws.cell(f, 2 + j).alignment = CENTRO
    ws.row_dimensions[f0 - 1].hidden = True
    fin_s = f0 + len(ficos)
    rango_s = f"B{f0 + 1}:{get_column_letter(1 + len(cltvs))}{fin_s}"
    # Formato condicional: referencia directa a la celda del corte (Parametros!B15)
    ws.conditional_formatting.add(rango_s, FormulaRule(formula=[f"B{f0 + 1}<Parametros!$B$15"], fill=FILL_ROJO))
    # Tabla de PD con mapa de calor
    f1 = fin_s + 2
    ws.cell(f1, 1, "PD 12 m").font = F_NEGRITA
    encabezado(ws, f1, 2, [f"CLTV {c}" for c in cltvs])
    for i, fico in enumerate(ficos):
        f = f1 + 1 + i
        c = ws.cell(f, 1, fico)
        c.font, c.number_format = F_NEGRITA, '"FICO "0'
        for j in range(len(cltvs)):
            col = get_column_letter(2 + j)
            ws.cell(f, 2 + j, f"=1/(1+EXP(({col}{f0 + 1 + i}-Offset)/Factor))").number_format = FMT_PCT2
            ws.cell(f, 2 + j).alignment = CENTRO
    rango_pd = f"B{f1 + 1}:{get_column_letter(1 + len(cltvs))}{f1 + len(ficos)}"
    ws.conditional_formatting.add(rango_pd, ColorScaleRule(start_type="min", start_color="F7FBFF",
                                                           mid_type="percentile", mid_value=50, mid_color="FDB57F",
                                                           end_type="max", end_color="C0392B"))
    nota_f = f1 + len(ficos) + 1
    ws.cell(nota_f, 1, "En la tabla de SCORE, rojo = por debajo del corte (se rechaza). "
                       "En la de PD, más oscuro = más riesgo.").font = F_NOTA

    # ---- 2) Utilidad de la cartera 2024 vs corte
    fu = nota_f + 3
    ws.cell(fu, 1, "2) Utilidad esperada de la cartera 2024 según el corte").font = F_SUBT
    ws.cell(fu + 1, 1, "Distribución real del score de la cosecha 2024 (49,818 préstamos) en bandas de 5 puntos, "
                       "exportada desde Python. PD = la del modelo; EAD = saldo original. "
                       "Usa LGD y Margen de la hoja Parametros.").font = F_NOTA
    cartera = cartera.assign(banda=(cartera["score"] // 5) * 5, pd_ead=cartera["pd"] * cartera["ead"])
    bandas = cartera.groupby("banda").agg(n=("score", "size"), defaults=("default", "sum"), pd_media=("pd", "mean"),
                                          ead=("ead", "sum"), pd_ead=("pd_ead", "sum")).reset_index()
    fb = fu + 3
    cols_b = ["Banda (score desde)", "Préstamos", "Defaults reales", "PD media", "EAD (USD)", "Σ PD·EAD (USD)"]
    encabezado(ws, fb, 1, cols_b)
    for i, r in bandas.iterrows():
        f = fb + 1 + i
        valores = [int(r["banda"]), int(r["n"]), int(r["defaults"]), r["pd_media"], r["ead"], r["pd_ead"]]
        for j, (v, fmt) in enumerate(zip(valores, ("0", FMT_INT, FMT_INT, FMT_PCT2, FMT_USD, FMT_USD))):
            c = ws.cell(f, 1 + j, v)
            c.number_format, c.border, c.font = fmt, BORDE, F_NORMAL
    lb = fb + len(bandas)
    R = lambda col: f"${col}${fb + 1}:${col}${lb}"  # noqa: E731

    # Tabla de cortes (a la derecha)
    cc = 8  # columna H
    encabezado(ws, fb, cc, ["Corte (score ≥)", "Aprobación", "Default real aprobados", "EL (USD)",
                            "Ingreso (USD)", "Utilidad (USD)"])
    for i, r in bandas.iterrows():
        f = fb + 1 + i
        L = lambda k: get_column_letter(cc + k)  # noqa: E731
        ws.cell(f, cc, int(r["banda"])).number_format = "0"
        crit = f'">="&{L(0)}{f}'
        ws.cell(f, cc + 1, f"=SUMIFS({R('B')},{R('A')},{crit})/SUM({R('B')})").number_format = FMT_PCT1
        ws.cell(f, cc + 2, f"=IFERROR(SUMIFS({R('C')},{R('A')},{crit})/SUMIFS({R('B')},{R('A')},{crit}),0)"
                ).number_format = FMT_PCT2
        ws.cell(f, cc + 3, f"=LGD*SUMIFS({R('F')},{R('A')},{crit})").number_format = FMT_USD
        ws.cell(f, cc + 4, f"=Margen*(SUMIFS({R('E')},{R('A')},{crit})-SUMIFS({R('F')},{R('A')},{crit}))"
                ).number_format = FMT_USD
        ws.cell(f, cc + 5, f"={L(4)}{f}-{L(3)}{f}").number_format = FMT_USD
        for k in range(6):
            ws.cell(f, cc + k).border = BORDE
            ws.cell(f, cc + k).font = F_NORMAL
    U = f"$M${fb + 1}:$M${lb}"
    fo = fb - 2
    ws.cell(fo, cc, "Corte óptimo (máx. utilidad):").font = F_NEGRITA
    c = ws.cell(fo, cc + 3, f"=INDEX($H${fb + 1}:$H${lb},MATCH(MAX({U}),{U},0))")
    c.font, c.fill, c.number_format = F_NEGRITA, FILL_RESULT, "0"
    ws.cell(fo, cc + 4, "Utilidad máx.:").font = F_NEGRITA
    c = ws.cell(fo, cc + 5, f"=MAX({U})")
    c.font, c.fill, c.number_format = F_NEGRITA, FILL_RESULT, FMT_MUSD
    ws.conditional_formatting.add(f"H{fb + 1}:M{lb}", FormulaRule(formula=[f"$M{fb + 1}=MAX({U})"], fill=FILL_VERDE))

    # Gráfico: utilidad vs corte
    graf = LineChart()
    graf.title = "Utilidad esperada 12m vs corte de score"
    graf.y_axis.title = "Utilidad (USD)"
    graf.x_axis.title = "Corte: score mínimo para aprobar"
    graf.add_data(Reference(ws, min_col=13, min_row=fb, max_row=lb), titles_from_data=True)
    graf.set_categories(Reference(ws, min_col=8, min_row=fb + 1, max_row=lb))
    graf.series[0].graphicalProperties.line.solidFill = "257DE0"
    graf.series[0].graphicalProperties.line.width = 22000
    graf.series[0].smooth = False
    graf.y_axis.number_format = '"$"#,##0,,"M"'
    graf.y_axis.majorGridlines.spPr = None
    graf.legend = None
    graf.roundedCorners = False
    graf.title.overlay = False
    graf.x_axis.title.overlay = False
    graf.y_axis.title.overlay = False
    graf.x_axis.delete = False
    graf.y_axis.delete = False
    graf.height, graf.width = 9, 18
    ws.add_chart(graf, f"O{fb}")

    ws.column_dimensions["A"].width = 20
    for col in "BCDEFGHIJKLM":
        ws.column_dimensions[col].width = 15
    for col in "HIJ":
        ws.column_dimensions[col].width = 21
    ws.row_dimensions[fb].height = 28
    for c in ws[fb]:
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.protection.sheet = True
    return ws


def clientes_sinteticos(tabla, specs, resumen, n=20, semilla=7) -> pd.DataFrame:
    """Clientes ficticios para la hoja Validacion: combinaciones de FICO, CLTV, DTI y deudores generadas al azar
    (no son préstamos del dataset de Freddie Mac, cuyos términos no permiten publicar filas).
    El 'score Python' se calcula con la misma función que puntuó la cartera (src.scorecard.puntuar)."""
    from src.scorecard import puntuar
    rng = np.random.default_rng(semilla)
    clientes = pd.DataFrame({
        "fico": rng.integers(600, 821, n), "cltv": rng.integers(30, 98, n),
        "dti": rng.integers(15, 51, n), "n_deudores": rng.choice([1, 2], n)})
    # Se fuerzan algunos extremos para cubrir todo el rango de puntos (tramos más bajos y más altos)
    clientes.loc[0, ["fico", "cltv", "dti", "n_deudores"]] = [620, 97, 50, 1]
    clientes.loc[1, ["fico", "cltv", "dti", "n_deudores"]] = [815, 40, 20, 2]
    x = pd.DataFrame({"credit_score": clientes["fico"].astype(float), "cltv": clientes["cltv"].astype(float),
                      "dti": clientes["dti"].astype(float), "varios_deudores": clientes["n_deudores"] > 1})
    esc = resumen["escala"]
    clientes["score"] = puntuar(x, specs, tabla, resumen["intercepto"], esc["offset"], esc["factor"])
    return clientes.sort_values("score").reset_index(drop=True)


def hoja_validacion(wb, tabla, specs, resumen):
    """20 clientes sintéticos: el score de Python y el de las fórmulas de Excel deben coincidir."""
    ws = wb.create_sheet("Validacion")
    ws["A1"], ws["A1"].font = "Validación: Excel vs Python", F_TITULO
    ws["A2"] = ("20 clientes sintéticos (combinaciones generadas de FICO, CLTV, DTI y deudores; no son préstamos reales). "
                "'Score Python' lo calcula src/scorecard.py con la misma función que puntuó la cartera; 'Score Excel' "
                "lo calculan las fórmulas de este libro. La diferencia debe ser 0.")
    ws["A2"].font = F_NOTA
    ws.merge_cells("A2:I3")
    ws["A2"].alignment = AJUSTE
    muestra = clientes_sinteticos(tabla, specs, resumen)
    encabezado(ws, 5, 1, ["#", "FICO", "CLTV (%)", "DTI (%)", "N.º deudores", "Score Python", "Score Excel",
                          "Diferencia", "PD Excel"])
    for i, (_, r) in enumerate(muestra.iterrows()):
        f = 6 + i
        ws.cell(f, 1, i + 1)
        ws.cell(f, 2, int(r["fico"]))
        ws.cell(f, 3, float(r["cltv"]))
        ws.cell(f, 4, float(r["dti"]))
        ws.cell(f, 5, int(r["n_deudores"]))
        ws.cell(f, 6, int(r["score"]))
        formula = "+".join(f_puntos(v, c)[1:] for v, c in
                           (("credit_score", f"B{f}"), ("cltv", f"C{f}"), ("dti", f"D{f}"), ("varios_deudores", f"E{f}")))
        ws.cell(f, 7, f"={formula}")
        ws.cell(f, 8, f"=G{f}-F{f}")
        ws.cell(f, 9, f"=1/(1+EXP((G{f}-Offset)/Factor))").number_format = FMT_PCT2
        for c in range(1, 10):
            ws.cell(f, c).border = BORDE
            ws.cell(f, c).font = F_NORMAL
            ws.cell(f, c).alignment = CENTRO
    fin = 5 + len(muestra)
    ws.cell(fin + 2, 1, "Máxima |diferencia|:").font = F_NEGRITA
    ws.cell(fin + 2, 4, f"=MAX(MAX(H6:H{fin}),-MIN(H6:H{fin}))")
    ws.cell(fin + 2, 4).font = F_NEGRITA
    ws.cell(fin + 3, 1, "Resultado:").font = F_NEGRITA
    ws.cell(fin + 3, 4, f'=IF(AND(MAX(H6:H{fin})=0,MIN(H6:H{fin})=0),"OK: Excel = Python","REVISAR")').font = F_NEGRITA
    ws.conditional_formatting.add(f"D{fin + 3}", CellIsRule(operator="equal", formula=['"OK: Excel = Python"'],
                                                            fill=FILL_VERDE))
    ws.conditional_formatting.add(f"H6:H{fin}", CellIsRule(operator="notEqual", formula=["0"], fill=FILL_ROJO))
    ws.cell(fin + 5, 1, "Nota: la PD de la tabla sale del score redondeado, así que difiere un poco de la PD exacta "
                        "del modelo logístico (el redondeo de puntos mueve la PD menos de un 4 %).").font = F_NOTA
    for col, w in zip("ABCDEFGHI", (5, 10, 10, 10, 13, 13, 13, 11, 11)):
        ws.column_dimensions[col].width = w
    ws.protection.sheet = True
    return fin


def hoja_instrucciones(wb, resumen):
    ws = wb.create_sheet("Instrucciones", 0)
    m = {r["muestra"]: r for r in resumen["metricas"]}["2024 (out-of-time)"]
    lineas = [
        ("Scorecard de probabilidad de default (PD) – hipotecas Freddie Mac", F_TITULO),
        ("Proyecto de portafolio · Credit Scoring & Riesgo de Cartera", F_NOTA),
        ("", None),
        ("¿Qué es?", F_SUBT),
        ("Un scorecard convierte el modelo de PD (regresión logística sobre WOE, 4 variables) en una suma de puntos. "
         "A más puntos, menos riesgo. Con el score se calcula la PD, se decide aprobar o rechazar con un corte y se "
         "estima la pérdida y la utilidad esperadas del préstamo.", F_NORMAL),
        ("", None),
        ("Cómo usarlo", F_SUBT),
        ("1. Evaluar_Cliente: escribe FICO, CLTV, DTI, n.º de deudores y monto en las celdas AMARILLAS. "
         "Verás los puntos de cada variable, el score, la PD, la decisión y la utilidad esperada.", F_NORMAL),
        ("2. Parametros: cambia el corte, la LGD, el margen o la escala (PDO); todo el libro se recalcula.", F_NORMAL),
        ("3. Sensibilidad: tabla FICO × CLTV (score y PD) y utilidad de toda la cartera 2024 según el corte, con gráfico.",
         F_NORMAL),
        ("4. Tabla_Puntos: los puntos de cada tramo, calculados con fórmula desde el WOE y el coeficiente β.", F_NORMAL),
        ("5. Validacion: 20 clientes sintéticos; el score de Excel coincide con el de Python (diferencia 0).", F_NORMAL),
        ("Convención de colores: amarillo con texto azul = dato editable; el resto son fórmulas. Las hojas están "
         "protegidas SIN contraseña (Revisar → Desproteger hoja) para evitar borrar fórmulas por accidente.", F_NOTA),
        ("", None),
        ("Definiciones", F_SUBT),
        ("Default: atraso de 90 días o más (o cierre con pérdida: venta a terceros, short sale, REO) dentro de los "
         "primeros 12 meses del préstamo. Los prepagos antes de 12 meses cuentan como buenos.", F_NORMAL),
        ("Escala: PDO = 20 (cada 20 puntos las odds buenos:malos se duplican) y 600 puntos = odds 50:1. "
         "Factor = PDO/ln2 = 28.85; Offset = 600 − Factor·ln(50) = 487.12.", F_NORMAL),
        ("PD = 1 / (1 + exp((score − Offset)/Factor)).  Ej.: 600 puntos → PD = 1/51 = 1.96 %.", F_NORMAL),
        ("Variables: FICO (puntaje de buró), CLTV (préstamo total / valor de la vivienda), DTI (deudas / ingreso) "
         "y si hay 2 o más deudores.", F_NORMAL),
        ("", None),
        ("Desempeño del modelo (cosecha 2024, fuera de tiempo)", F_SUBT),
        (f"Gini = {m['Gini']:.3f} (IC 95 %: {m['Gini_IC95_inf']:.3f}–{m['Gini_IC95_sup']:.3f}) · "
         f"KS = {m['KS']:.3f} · AUC = {m['AUC']:.3f} · PSI del score 2023→2024 = {resumen['psi_score']:.3f} (estable).",
         F_NORMAL),
        ("", None),
        ("Limitaciones", F_SUBT),
        ("Entrenado solo con préstamos YA APROBADOS por Freddie Mac (cartera prime): no ve a los rechazados "
         "(sesgo de selección). PD a 12 meses en años benignos (2023–2024). La utilidad usa un margen supuesto.", F_NORMAL),
        ("", None),
        ("Ejercicio: conectar los datos con Power Query (a mano)", F_SUBT),
        ("Power Query no se puede crear desde Python con openpyxl, así que este paso queda como ejercicio:", F_NORMAL),
        ("1. Datos → Obtener datos → Desde archivo → Desde texto/CSV → data/processed/mc_resumen.csv "
         "(o exporta scores_2024 a CSV desde Python).", F_NORMAL),
        ("2. En el editor de Power Query revisa los tipos de columna (número decimal, texto) y pulsa "
         "'Cerrar y cargar en…' → Tabla en una hoja nueva.", F_NORMAL),
        ("3. Datos → Actualizar todo vuelve a leer el CSV cuando regeneres los datos en Python.", F_NORMAL),
        ("", None),
        ("Origen: generado por src/generar_excel.py a partir de models/ y data/processed/ (reproducible).", F_NOTA),
    ]
    for i, (texto, fuente) in enumerate(lineas):
        c = ws.cell(1 + i, 1, texto)
        if fuente:
            c.font = fuente
        c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.column_dimensions["A"].width = 120
    ws.sheet_view.showGridLines = False
    return ws


def main():
    tabla, resumen, specs, cartera = cargar()
    wb = Workbook()
    wb.remove(wb.active)
    hoja_parametros(wb, resumen)
    hoja_tabla(wb, tabla, specs, resumen)
    hoja_cliente(wb, resumen)
    hoja_sensibilidad(wb, cartera)
    hoja_validacion(wb, tabla, specs, resumen)
    hoja_instrucciones(wb, resumen)
    wb.active = 0
    for ws in wb.worksheets:
        fijar_fuente(ws)
    SALIDA.parent.mkdir(exist_ok=True)
    wb.save(SALIDA)
    print("Escrito:", SALIDA)


if __name__ == "__main__":
    main()
