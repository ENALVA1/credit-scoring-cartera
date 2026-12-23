# Diccionario de Datos — Freddie Mac Single-Family Loan-Level Dataset

> Documento de referencia para el proyecto de Credit Scoring & Riesgo de Cartera.
> Basado en el **General User Guide oficial (enero 2026)** de Freddie Mac.
> Sube este archivo a la **memoria del proyecto de Claude**. Los datos crudos van en tu carpeta local `data/raw/`, NO aquí.

---

## 1. Estructura y formato de los archivos

Cada vintage (año/trimestre) tiene **dos archivos**, uno de originación y uno de desempeño mensual:

| Tipo de dataset | Archivo | Contenido | Delimitador |
|---|---|---|---|
| Muestra (sample) | `sample_orig_YYYY.txt` | Originación | Pipe `\|` |
| Muestra (sample) | `sample_svcg_YYYY.txt` | Desempeño mensual | Pipe `\|` |
| Completo (standard) | `historical_data_YYYYQn.txt` | Originación | Pipe `\|` |
| Completo (standard) | `historical_data_time_YYYYQn.txt` | Desempeño mensual | Pipe `\|` |

**Puntos críticos para leer los archivos correctamente:**

- **Sin encabezados.** Los archivos NO traen fila de nombres de columna. El orden de las columnas es fijo (por posición). Por eso este diccionario es imprescindible: tú le pones los nombres al cargar.
- **Delimitador pipe (`|`)**, no coma. En pandas: `pd.read_csv(ruta, sep='|', header=None, names=[...])`.
- **Fechas en formato `YYYYMM`** (ej. `201207` = julio 2012). Son texto/entero, no fecha nativa; hay que parsearlas.
- **Llave de unión:** ambos archivos se unen por **`LOAN_SEQUENCE_NUMBER`**. Un préstamo tiene 1 fila en originación y N filas en desempeño (una por mes).

---

## 2. Archivo de ORIGINACIÓN (`orig`) — 32 columnas

Estas son tus **variables predictoras** (características del préstamo al inicio). Orden por posición:

| # | Nombre sugerido | Descripción | Valores válidos / notas | Tipo |
|---|---|---|---|---|
| 1 | `credit_score` | Score crediticio del borrower al originar | 300–850; `9999` = No disponible | Num |
| 2 | `first_payment_date` | Fecha del primer pago programado | `YYYYMM` | Fecha |
| 3 | `first_time_homebuyer_flag` | ¿Comprador primerizo? | `Y`/`N`/`9` | Alpha |
| 4 | `maturity_date` | Fecha del último pago programado | `YYYYMM` | Fecha |
| 5 | `msa` | Área estadística metropolitana | Código de 5 dígitos; nulo si no aplica | Num |
| 6 | `mi_pct` | % de cobertura de seguro hipotecario | 1–55; `0` = sin MI; `999` = No disp. | Num |
| 7 | `number_of_units` | N.º de unidades del inmueble | 1–4; `99` = No disp. | Num |
| 8 | `occupancy_status` | Uso del inmueble | `P`=Principal, `I`=Inversión, `S`=Segunda vivienda, `9`=No disp. | Alpha |
| 9 | `cltv` | Loan-to-Value combinado original (%) | Rango varía por trimestre; `999` = No disp. | Num |
| 10 | `dti` | Debt-to-Income original (%) | 0–65; `999` = No disp. | Num |
| 11 | `original_upb` | Saldo original del préstamo | Redondeado al millar más cercano | Num |
| 12 | `ltv` | Loan-to-Value original (%) | Rango varía; `999` = No disp. | Num |
| 13 | `original_interest_rate` | Tasa de interés original | Decimal | Num |
| 14 | `channel` | Canal de originación | `R`=Retail, `B`=Broker, `C`=Correspondent, `T`=TPO no esp., `9`=No disp. | Alpha |
| 15 | `ppm_flag` | ¿Penalidad por prepago? | `Y`/`N` | Alpha |
| 16 | `amortization_type` | Tipo de amortización | `FRM` (fijo) / `ARM` (ajustable) | Alpha |
| 17 | `property_state` | Estado (EE.UU.) del inmueble | Abreviatura de 2 letras | Alpha |
| 18 | `property_type` | Tipo de propiedad | `CO`,`PU`,`MH`,`SF`,`CP`; `99`=No disp. | Alpha |
| 19 | `postal_code` | Primeros 3 dígitos del ZIP + `00` | `00` = Desconocido | Num |
| 20 | `loan_sequence_number` | **ID único del préstamo (llave)** | `PYYQnXXXXXXX` | Alfanum |
| 21 | `loan_purpose` | Propósito del préstamo | `P`=Compra, `C`=Refi cash-out, `N`=Refi no cash-out, `R`=Refi no esp., `9`=No disp. | Alpha |
| 22 | `original_loan_term` | Plazo original (meses) | Maturity − First Payment + 1 | Num |
| 23 | `number_of_borrowers` | N.º de deudores | 01–10; `99`=No disp. | Num |
| 24 | `seller_name` | Vendedor del préstamo a Freddie Mac | Nombre u "Other Sellers" | Alfanum |
| 25 | `servicer_name` | Administrador del préstamo | Nombre u "Other Servicers" | Alfanum |
| 26 | `super_conforming_flag` | ¿Excede límites conforming? | `Y` / espacio | Alpha |
| 27 | `pre_harp_loan_seq_number` | ID del préstamo pre-refinanciación (Relief Refi) | `PYYQnXXXXXXX` o vacío | Alfanum |
| 28 | `program_indicator` | Programa especial de elegibilidad | `H`=Home Possible, `F`=HFA Advantage, `R`=Refi Possible, `9`=No disp. | Alfanum |
| 29 | `relief_refinance_indicator` | ¿Es Relief Refinance? | `Y` / espacio | Alpha |
| 30 | `property_valuation_method` | Método de tasación | `1`–`4`, `7`=No disp. | Num |
| 31 | `io_indicator` | ¿Solo pago de intereses (interest-only)? | `Y`/`N` | Alpha |
| 32 | `mi_cancellation_indicator` | ¿Se canceló el seguro hipotecario? | `Y`/`N`/`7`/`9` | Alfanum |

**Variables más útiles para el modelo de PD:** `credit_score`, `dti`, `ltv`, `cltv`, `original_interest_rate`, `original_upb`, `loan_purpose`, `occupancy_status`, `number_of_borrowers`, `first_time_homebuyer_flag`, `channel`, `property_type`, `property_state`, `original_loan_term`, `mi_pct`.

---

## 3. Archivo de DESEMPEÑO MENSUAL (`svcg` / `time`) — 32 columnas

De aquí construyes tu **variable objetivo (default)**. Una fila por préstamo por mes.

| # | Nombre sugerido | Descripción | Valores válidos / notas | Tipo |
|---|---|---|---|---|
| 1 | `loan_sequence_number` | **ID único del préstamo (llave)** | `PYYQnXXXXXXX` | Alfanum |
| 2 | `monthly_reporting_period` | Mes de reporte de esta fila | `YYYYMM` | Fecha |
| 3 | `current_actual_upb` | Saldo actual del préstamo | Decimal | Num |
| 4 | `current_loan_delinquency_status` | **Estado de morosidad** (clave para el default) | Ver códigos abajo | Alfanum |
| 5 | `loan_age` | Meses desde originación | | Num |
| 6 | `remaining_months_to_maturity` | Meses restantes hasta vencimiento | | Num |
| 7 | `defect_settlement_date` | Fecha de resolución de defecto | `YYYYMM` o vacío | Fecha |
| 8 | `modification_flag` | ¿Préstamo modificado? | `Y`=periodo actual, `P`=previo, nulo=no | Alpha |
| 9 | `zero_balance_code` | **Motivo por el que el saldo llegó a cero** (clave) | Ver códigos abajo | Num |
| 10 | `zero_balance_effective_date` | Fecha del evento de saldo cero | `YYYYMM` o vacío | Fecha |
| 11 | `current_interest_rate` | Tasa de interés actual | Decimal | Num |
| 12 | `current_deferred_upb` | UPB no generador de intereses (diferido) | Monto | Num |
| 13 | `ddlpi` | Fecha del último pago de cuota (Due Date of Last Paid Installment) | `YYYYMM` | Fecha |
| 14 | `mi_recoveries` | Recuperaciones del seguro hipotecario | Monto | Num |
| 15 | `net_sale_proceeds` | Ingreso neto por disposición del inmueble | Monto o `U`=desconocido | Alfanum |
| 16 | `non_mi_recoveries` | Otras recuperaciones (no MI) | Monto | Num |
| 17 | `total_expenses` | Gastos totales de recuperación | Monto | Num |
| 18 | `legal_costs` | Costos legales | Monto | Num |
| 19 | `maintenance_costs` | Mantenimiento y preservación | Monto | Num |
| 20 | `taxes_and_insurance` | Impuestos y seguros | Monto | Num |
| 21 | `miscellaneous_expenses` | Otros gastos | Monto | Num |
| 22 | `actual_loss` | **Pérdida real (Actual Loss)** — útil para LGD | Monto (ver fórmula abajo) | Num |
| 23 | `cumulative_modification_cost` | Costo acumulado de modificación | Monto | Num |
| 24 | `step_modification_flag` | ¿Modificación con tasa escalonada? | `Y`/`N`/nulo | Alpha |
| 25 | `payment_deferral_flag` | ¿Diferimiento de pago? | `Y`/`P`/nulo | Alpha |
| 26 | `eltv` | LTV estimado actual (por AVM) | 1–998; `999`=desc.; nulo=no disp. | Num |
| 27 | `zero_balance_removal_upb` | UPB al momento del saldo cero | Monto | Num |
| 28 | `delinquent_accrued_interest` | Interés devengado moroso al default | Monto | Num |
| 29 | `delinquency_due_to_disaster` | ¿Morosidad por desastre? | `Y`/nulo | Alpha |
| 30 | `borrower_assistance_status_code` | Plan de asistencia al deudor | `F`=Forbearance, `R`=Repayment, `T`=Trial, nulo=no | Alpha |
| 31 | `current_month_modification_cost` | Costo de modificación del mes | Monto | Num |
| 32 | `interest_bearing_upb` | UPB generador de intereses | Monto | Num |

---

## 4. Códigos clave

### 4.1 Estado de morosidad (`current_loan_delinquency_status`)

| Código | Significado |
|---|---|
| `0` | Al día (o menos de 30 días de mora) |
| `1` | 30–59 días de mora |
| `2` | 60–89 días de mora |
| `3` | 90–119 días de mora |
| `4`, `5`, … | 120+ días y en aumento (cada número = 30 días más) |
| `RA` | REO Acquisition (inmueble adjudicado) |

### 4.2 Zero Balance Codes (`zero_balance_code`) — cómo terminó el préstamo

| Código | Motivo | ¿Es evento de crédito (malo)? |
|---|---|---|
| `01` | Prepago o vencimiento (pago voluntario) | No (bueno / salió sano) |
| `02` | Venta a tercero (Third Party Sale) | **Sí** |
| `03` | Short Sale o Charge Off | **Sí** |
| `09` | REO Disposition (adjudicación y venta) | **Sí** |
| `15` | Whole Loan Sale | Depende (normalmente se excluye) |
| `16` | Reperforming Loan Securitization | Depende (normalmente se excluye) |
| `96` | Defecto antes de otro evento de terminación | Caso especial (revisar/excluir) |

---

## 5. Cómo definir la variable objetivo (DEFAULT) — la decisión clave

A diferencia de Lending Club, aquí el default **no viene como etiqueta lista**; hay que construirlo desde el archivo de desempeño. Hay dos enfoques estándar, ambos válidos y defendibles en entrevista:

**Enfoque A — Default por morosidad severa (el más común):**
Un préstamo es "default" si en **algún** mes de su historial de desempeño alcanza **90+ días de mora** (es decir, `current_loan_delinquency_status >= 3`), o si termina en un evento de crédito (`zero_balance_code` en `02`, `03`, `09`). Este es el enfoque más limpio y transparente.

**Enfoque B — Default por evento de pérdida / terminación adversa:**
Default = préstamo con `zero_balance_code` en `{02, 03, 09}` (venta a tercero, short sale/charge off, o REO). Más conservador; se enfoca en pérdidas materializadas.

**Recomendación para tu proyecto:** usa el **Enfoque A** (90+ días de mora como primer disparo del default), que es el estándar de Basilea y el más aceptado. Documenta la fecha del primer evento de default para poder hacer análisis de cosechas.

**Reglas de exclusión importantes (evitan sesgos):**
- Excluye préstamos que aún son muy jóvenes y no tuvieron ventana de observación suficiente (por eso 2023 es mejor que 2025 para entrenar: más historia).
- Trata con cuidado los `zero_balance_code` `15`, `16` y `96` — normalmente se excluyen del "malo" porque no son eventos de crédito puros.
- No uses variables de desempeño futuro (ej. `actual_loss`, recuperaciones) como predictoras: solo se conocen DESPUÉS del default → sería *data leakage*.

---

## 6. LGD y EAD para el Monte Carlo (Fase 3)

Tu simulación necesita tres ingredientes por préstamo:

- **PD** → sale de tu modelo (Fase 2).
- **EAD (Exposure at Default)** → usa `current_actual_upb` al momento del default, o `original_upb` como aproximación.
- **LGD (Loss Given Default)** → **este dataset te permite calcularlo real**, no asumirlo. Para los préstamos que sí cayeron en default y tienen disposición, `actual_loss / zero_balance_removal_upb` te da la severidad de la pérdida. Promedia esos casos para obtener una LGD empírica. Ese es un plus enorme: *"estimé la LGD empíricamente a partir de las pérdidas reales, en vez de asumir un valor de industria."*

Fórmula oficial de Actual Loss (ya viene calculada en la columna 22, pero conviene entenderla):
`Actual Loss = (Zero Balance Removal UPB + Delinquent Accrued Interest) − Net Sale Proceeds − MI Recoveries − Non-MI Recoveries − Expenses`

---

## 7. Notas de manejo (datos pesados)

- Los archivos de **desempeño** son los pesados (millones de filas: un préstamo × muchos meses). Los de **originación** son más livianos (una fila por préstamo).
- Convierte a **Parquet** con tipos optimizados apenas cargues: reduce tamaño y acelera lecturas. Parte de tu historia de "manejo de datos grandes".
- Para el modelo de PD trabajas a nivel **préstamo** (una fila por préstamo), así que del archivo de desempeño necesitas **colapsar** el historial mensual a un resumen por préstamo (¿alcanzó 90+ mora?, ¿cuál fue su zero_balance_code final?, ¿UPB al default?).
- Herramientas recomendadas para el tamaño: **DuckDB** (SQL sobre archivos sin cargar todo en RAM) o **Polars** (más rápido que pandas). Ambas lucen muy bien en un proyecto de datos pesados.

---

*Fuente: Freddie Mac — Single-Family Loan-Level Dataset General User Guide (enero 2026). Documento de referencia interno del proyecto.*
