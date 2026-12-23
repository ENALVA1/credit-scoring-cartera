-- =============================================================================
-- 02_feature_store.sql
-- Construye las variables (features) y la tabla analítica (ABT, Analytical
-- Base Table): una fila por préstamo = features de originación + target.
--
-- Entrada : orig_limpia (de 01_limpieza_originacion.sql)
--           target_raw  (data/processed/target_*.parquet, del notebook 02)
-- Salida  : abt
--
-- REGLA DE ORO: las features salen SOLO de la originación, es decir, de lo que
-- el banco sabía el día en que aprobó el préstamo. Usar el desempeño (pagos,
-- pérdidas) sería "data leakage": el modelo vería el futuro.
--
-- Portabilidad: CTEs, window functions y percentile_cont(...) WITHIN GROUP son
-- SQL estándar y funcionan igual en PostgreSQL.
-- =============================================================================

CREATE OR REPLACE TABLE abt AS
WITH
-- 1) Mediana de tasa por mes de originación y tipo de plazo.
--    Los créditos a 15 años tienen tasas más bajas que los de 30, así que se
--    comparan solo contra préstamos del mismo grupo de plazo.
mediana_tasa AS (
    SELECT
        first_payment_date,
        original_loan_term <= 180 AS plazo_corto,
        percentile_cont(0.5) WITHIN GROUP (ORDER BY original_interest_rate) AS tasa_mediana_mes
    FROM orig_limpia
    GROUP BY 1, 2
),

-- 2) Features a nivel préstamo
features AS (
    SELECT
        o.loan_sequence_number,
        o.vintage,

        -- Variables limpias originales (las usará el binning WOE)
        o.credit_score, o.dti, o.ltv, o.cltv, o.mi_pct,
        o.original_upb, o.original_interest_rate, o.original_loan_term,
        o.number_of_units, o.number_of_borrowers,
        o.primera_vivienda, o.ocupacion, o.canal, o.tipo_propiedad, o.proposito,
        o.metodo_valuacion, o.programa, o.property_state, o.msa,
        o.first_payment_date,

        -- Bandas de FICO (cortes habituales de la industria hipotecaria)
        CASE
            WHEN o.credit_score IS NULL THEN 'Sin dato'
            WHEN o.credit_score < 660   THEN '1. <660'
            WHEN o.credit_score < 700   THEN '2. 660-699'
            WHEN o.credit_score < 740   THEN '3. 700-739'
            WHEN o.credit_score < 780   THEN '4. 740-779'
            ELSE                             '5. 780+'
        END AS fico_banda,

        -- Bandas de LTV y flag de LTV alto (>80: el seguro hipotecario es obligatorio)
        CASE
            WHEN o.ltv IS NULL THEN 'Sin dato'
            WHEN o.ltv <= 60   THEN '1. <=60'
            WHEN o.ltv <= 80   THEN '2. 61-80'
            WHEN o.ltv <= 90   THEN '3. 81-90'
            WHEN o.ltv <= 95   THEN '4. 91-95'
            ELSE                    '5. >95'
        END AS ltv_banda,
        o.ltv > 80 AS ltv_alto,
        o.ltv_mayor_100,

        -- Bandas de DTI (43 % es el umbral de "Qualified Mortgage")
        CASE
            WHEN o.dti IS NULL THEN 'Sin dato'
            WHEN o.dti <= 36   THEN '1. <=36'
            WHEN o.dti <= 43   THEN '2. 37-43'
            ELSE                    '3. >43'
        END AS dti_banda,

        -- CLTV - LTV > 0 indica una segunda hipoteca sobre la misma casa
        o.cltv - o.ltv       AS cltv_menos_ltv,
        o.cltv > o.ltv       AS tiene_segunda_hipoteca,

        -- Monto en logaritmo: el monto es muy asimétrico (cola larga a la derecha)
        ln(o.original_upb)   AS log_upb,

        -- Spread de tasa: cuánto más paga este cliente que la mediana de su mes.
        -- El precio ya refleja el riesgo que vio el banco (señal fuerte).
        o.original_interest_rate - m.tasa_mediana_mes AS spread_tasa,

        o.number_of_borrowers > 1                     AS varios_deudores,
        o.ocupacion = 'Inversion'                     AS es_inversion,
        o.proposito = 'Refi cash-out'                 AS es_cash_out,
        o.original_loan_term <= 180                   AS plazo_corto,
        coalesce(o.mi_pct, 0) > 0                     AS tiene_seguro_hipotecario,

        -- Concentración: % de la cosecha en el mismo estado (window function)
        100.0 * count(*) OVER (PARTITION BY o.vintage, o.property_state)
              / count(*) OVER (PARTITION BY o.vintage) AS pct_cartera_estado
    FROM orig_limpia o
    JOIN mediana_tasa m
      ON m.first_payment_date = o.first_payment_date
     AND m.plazo_corto = (o.original_loan_term <= 180)
)

-- 3) Unión con el target: solo préstamos incluidos en la muestra (notebook 02)
SELECT
    f.*,
    CAST(t.default_12m AS INTEGER) AS default_12m
FROM features f
JOIN target_raw t
  ON t.loan_sequence_number = f.loan_sequence_number
WHERE t.incluido;
