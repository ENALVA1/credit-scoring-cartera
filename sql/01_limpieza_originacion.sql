-- =============================================================================
-- 01_limpieza_originacion.sql
-- Limpieza de la tabla de ORIGINACIÓN de Freddie Mac (cosechas 2023 y 2024).
--
-- Entrada : orig_raw   (31 columnas del archivo + columna vintage), creada por
--                      el notebook 03 a partir de data/raw/sample_orig_*.txt
-- Salida  : orig_limpia (una fila por préstamo, tipos limpios)
--
-- Reglas:
--   1. Códigos centinela "No disponible" -> NULL (no son valores reales).
--   2. Códigos '9' / '99' en categóricas -> 'Desconocido'.
--   3. Fechas YYYYMM (texto) -> DATE (primer día del mes).
--   4. Se eliminan columnas constantes o vacías (sin información):
--      pre_harp_loan_seq_number, relief_refinance_indicator, io_indicator,
--      mi_cancellation_indicator, ppm_flag y amortization_type (las dos
--      últimas tienen un único valor en 2023-2024: sin penalidad / FRM).
--   5. LTV > 100 se conserva (son 4 casos) pero se marca para revisión.
--
-- SQL estándar (CASE, CAST, CTE); lo único específico de DuckDB es
-- strptime(), que en PostgreSQL sería to_date(x, 'YYYYMM').
-- =============================================================================

CREATE OR REPLACE TABLE orig_limpia AS
WITH centinelas AS (
    -- Paso 1: centinelas numéricos a NULL
    SELECT
        loan_sequence_number,
        vintage,
        CASE WHEN credit_score = 9999        THEN NULL ELSE credit_score        END AS credit_score,
        CASE WHEN dti = 999                  THEN NULL ELSE dti                 END AS dti,
        CASE WHEN ltv = 999                  THEN NULL ELSE ltv                 END AS ltv,
        CASE WHEN cltv = 999                 THEN NULL ELSE cltv                END AS cltv,
        CASE WHEN mi_pct = 999               THEN NULL ELSE mi_pct              END AS mi_pct,
        CASE WHEN number_of_units = 99       THEN NULL ELSE number_of_units     END AS number_of_units,
        CASE WHEN number_of_borrowers = 99   THEN NULL ELSE number_of_borrowers END AS number_of_borrowers,
        original_upb,
        original_interest_rate,
        original_loan_term,
        first_payment_date,
        maturity_date,
        first_time_homebuyer_flag,
        occupancy_status,
        channel,
        property_type,
        loan_purpose,
        property_valuation_method,
        program_indicator,
        super_conforming_flag,
        property_state,
        postal_code,
        msa,
        seller_name
    FROM orig_raw
),
categoricas AS (
    -- Paso 2 y 3: categóricas legibles y fechas como DATE
    SELECT
        loan_sequence_number,
        vintage,
        credit_score, dti, ltv, cltv, mi_pct, number_of_units, number_of_borrowers,
        original_upb, original_interest_rate, original_loan_term,

        -- Fechas: '202305' -> 2023-05-01
        CAST(strptime(first_payment_date, '%Y%m') AS DATE)  AS first_payment_date,
        CAST(strptime(maturity_date, '%Y%m') AS DATE)       AS maturity_date,

        CASE first_time_homebuyer_flag WHEN 'Y' THEN 'Si' WHEN 'N' THEN 'No'
             ELSE 'Desconocido' END                                     AS primera_vivienda,
        CASE occupancy_status WHEN 'P' THEN 'Principal' WHEN 'I' THEN 'Inversion'
             WHEN 'S' THEN 'Segunda vivienda' ELSE 'Desconocido' END    AS ocupacion,
        CASE channel WHEN 'R' THEN 'Retail' WHEN 'B' THEN 'Broker'
             WHEN 'C' THEN 'Correspondent' WHEN 'T' THEN 'TPO'
             ELSE 'Desconocido' END                                     AS canal,
        CASE property_type WHEN 'SF' THEN 'Unifamiliar' WHEN 'PU' THEN 'PUD'
             WHEN 'CO' THEN 'Condominio' WHEN 'MH' THEN 'Prefabricada'
             WHEN 'CP' THEN 'Cooperativa' ELSE 'Desconocido' END        AS tipo_propiedad,
        CASE loan_purpose WHEN 'P' THEN 'Compra' WHEN 'C' THEN 'Refi cash-out'
             WHEN 'N' THEN 'Refi sin retiro' ELSE 'Desconocido' END     AS proposito,
        CASE property_valuation_method WHEN '1' THEN 'ACE (sin tasacion)'
             WHEN '2' THEN 'Tasacion completa' WHEN '3' THEN 'Otra'
             WHEN '4' THEN 'ACE + PDR' ELSE 'Desconocido' END          AS metodo_valuacion,
        -- Vacío en program_indicator = el préstamo no está en un programa especial
        CASE program_indicator WHEN 'H' THEN 'Home Possible' WHEN 'F' THEN 'HFA Advantage'
             WHEN 'R' THEN 'Refi Possible' WHEN '9' THEN 'Desconocido'
             ELSE 'Ninguno' END                                         AS programa,
        coalesce(super_conforming_flag, 'N') = 'Y'                      AS super_conforming,
        property_state,
        postal_code,
        -- Vacío en MSA = la propiedad está fuera de un área metropolitana
        coalesce(msa, 'No-MSA')                                         AS msa,
        seller_name
    FROM centinelas
)
SELECT
    *,
    ltv > 100 AS ltv_mayor_100     -- Paso 5: se marca para revisión
FROM categoricas;
