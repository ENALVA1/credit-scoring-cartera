"""Utilidades compartidas para leer los archivos Freddie Mac (originación y desempeño).

Los esquemas se definen una sola vez aquí y los usan todos los notebooks.
Las fechas YYYYMM y los códigos se leen como texto a propósito: así se conservan
los ceros a la izquierda ('00', '01', ...) y valores como 'RA'.
"""
from pathlib import Path

# --------------------------------------------------------------------------- rutas


def encontrar_raiz(inicio: Path | None = None) -> Path:
    """Sube por los directorios padre hasta encontrar la carpeta data/raw."""
    inicio = (inicio or Path.cwd()).resolve()
    for carpeta in [inicio, *inicio.parents]:
        if (carpeta / "data" / "raw").is_dir():
            return carpeta
    raise FileNotFoundError("No se encontró data/raw en ningún directorio padre")


# --------------------------------------------------------------------------- esquemas

# ORIGINACIÓN: 31 columnas (el sample NO trae servicer_name; ver notebook 01)
ESQUEMA_ORIG = {
    "credit_score": "INTEGER",
    "first_payment_date": "VARCHAR",
    "first_time_homebuyer_flag": "VARCHAR",
    "maturity_date": "VARCHAR",
    "msa": "VARCHAR",
    "mi_pct": "INTEGER",
    "number_of_units": "INTEGER",
    "occupancy_status": "VARCHAR",
    "cltv": "INTEGER",
    "dti": "INTEGER",
    "original_upb": "BIGINT",
    "ltv": "INTEGER",
    "original_interest_rate": "DOUBLE",
    "channel": "VARCHAR",
    "ppm_flag": "VARCHAR",
    "amortization_type": "VARCHAR",
    "property_state": "VARCHAR",
    "property_type": "VARCHAR",
    "postal_code": "VARCHAR",
    "loan_sequence_number": "VARCHAR",
    "loan_purpose": "VARCHAR",
    "original_loan_term": "INTEGER",
    "number_of_borrowers": "INTEGER",
    "seller_name": "VARCHAR",
    "super_conforming_flag": "VARCHAR",
    "pre_harp_loan_seq_number": "VARCHAR",
    "program_indicator": "VARCHAR",
    "relief_refinance_indicator": "VARCHAR",
    "property_valuation_method": "VARCHAR",
    "io_indicator": "VARCHAR",
    "mi_cancellation_indicator": "VARCHAR",
}

# DESEMPEÑO MENSUAL: 35 campos observados = 32 del diccionario + 3 extra (ver notebook 02)
ESQUEMA_PERF = {
    "loan_sequence_number": "VARCHAR",
    "monthly_reporting_period": "VARCHAR",          # YYYYMM
    "current_actual_upb": "DOUBLE",
    "current_loan_delinquency_status": "VARCHAR",   # '00','01',... o 'RA'
    "loan_age": "INTEGER",
    "remaining_months_to_maturity": "INTEGER",
    "defect_settlement_date": "VARCHAR",
    "modification_flag": "VARCHAR",
    "zero_balance_code": "VARCHAR",                 # '01','02','03','09','15','16','96'
    "zero_balance_effective_date": "VARCHAR",
    "current_interest_rate": "DOUBLE",
    "current_deferred_upb": "DOUBLE",
    "ddlpi": "VARCHAR",
    "mi_recoveries": "DOUBLE",
    "net_sale_proceeds": "VARCHAR",                 # puede traer 'U' (desconocido)
    "non_mi_recoveries": "DOUBLE",
    "total_expenses": "DOUBLE",
    "legal_costs": "DOUBLE",
    "maintenance_costs": "DOUBLE",
    "taxes_and_insurance": "DOUBLE",
    "miscellaneous_expenses": "DOUBLE",
    "actual_loss": "DOUBLE",
    "cumulative_modification_cost": "DOUBLE",
    "step_modification_flag": "VARCHAR",
    "payment_deferral_flag": "VARCHAR",
    "eltv": "INTEGER",                              # 999 = desconocido
    "zero_balance_removal_upb": "DOUBLE",
    "delinquent_accrued_interest": "DOUBLE",
    "delinquency_due_to_disaster": "VARCHAR",
    "borrower_assistance_status_code": "VARCHAR",
    "current_month_modification_cost": "DOUBLE",
    "interest_bearing_upb": "DOUBLE",
    # --- campos 33-35: no están en el diccionario; nombres provisionales ---
    "extra_33_indicador": "VARCHAR",                # valores Y / N / 7
    "current_servicer_name": "VARCHAR",             # nombre del administrador
    "extra_35_monto": "DOUBLE",                     # 0.00 o vacío
}


def columnas_sql(esquema: dict) -> str:
    """Convierte un dict {col: tipo} al struct que espera read_csv de DuckDB."""
    return "{" + ", ".join(f"'{c}': '{t}'" for c, t in esquema.items()) + "}"


def sql_leer_txt(ruta: Path, esquema: dict) -> str:
    """Expresión SQL que lee un .txt de Freddie Mac con un esquema explícito."""
    ruta_sql = Path(ruta).as_posix()
    return (f"read_csv('{ruta_sql}', delim='|', header=false, auto_detect=false, "
            f"quote='', columns={columnas_sql(esquema)})")


def contar_campos(ruta: Path) -> dict:
    """Cuenta cuántos campos '|' tiene cada línea del archivo (debe ser constante)."""
    conteo: dict = {}
    with open(ruta, encoding="utf-8") as f:
        for linea in f:
            n = len(linea.rstrip("\n").split("|"))
            conteo[n] = conteo.get(n, 0) + 1
    return conteo
