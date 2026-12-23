# Credit Scoring y Riesgo de Cartera Hipotecaria

Sistema *end-to-end* de **probabilidad de default (PD), scorecard, pérdida esperada y capital económico** sobre préstamos hipotecarios reales de Freddie Mac. Cubre el ciclo completo de un área de riesgo de crédito: datos → feature store en SQL → modelo validado → scorecard para el comité → simulación Monte Carlo de pérdidas → dashboard de monitoreo.

## Resumen ejecutivo

**Problema.** Un banco necesita decidir a quién prestar, cuánto puede perder su cartera en un año normal (pérdida esperada) y cuánto capital debe reservar para un año muy malo (pérdida inesperada).

**Solución.**
- Un modelo de PD (regresión logística sobre WOE) entrenado con la cosecha 2023 y validado *out-of-time* con la cosecha 2024.
- Un scorecard de puntos con su punto de corte económico, en Excel listo para el comité.
- Una simulación Monte Carlo de pérdidas con correlación entre deudores (modelo de un factor de Vasicek, el de Basilea II/III).
- Un dashboard en Power BI con un semáforo de estabilidad y calibración.

**Resultados (cartera 2024: 50 000 préstamos, 16 900 M USD de exposición).**

| Métrica | Valor |
|---|---|
| Gini out-of-time (IC 95 % bootstrap) | **0.627** [0.584 – 0.674] (entrenamiento 0.654) |
| KS out-of-time | **0.505** |
| AUC out-of-time | 0.814 |
| PSI del score 2023 → 2024 | 0.009 (estable) |
| Calibración global 2024 | O/E = 1.00 (286 defaults observados frente a 285.5 esperados) |
| Scorecard | PDO 20, score 600 = odds 50:1, corte **580** (aprobación 98.6 %) |
| Pérdida esperada (EL) a 12 meses | **20.4 M USD** |
| VaR 99.9 % | **227.8 M USD** |
| Capital económico (VaR 99.9 − EL) | **207.4 M USD** (1.23 % de la EAD), frente a 201.3 M con la fórmula IRB de Basilea |
| Efecto de la correlación | sin correlación el capital sería 6.9 M: **30 veces menos** |

## Arquitectura

```mermaid
flowchart LR
    A[Freddie Mac<br/>originación + desempeño<br/>.txt, 2023 y 2024] --> B[DuckDB + SQL<br/>limpieza y<br/>feature store]
    B --> C[Variable objetivo<br/>90+ días o pérdida<br/>en 12 meses]
    C --> D[WOE / IV / PSI<br/>selección de variables]
    D --> E[Regresión logística<br/>+ challenger LightGBM]
    E --> F[Scorecard<br/>PDO 20 · corte 580]
    E --> G[LGD empírica<br/>+ Monte Carlo Vasicek]
    F --> H[Excel<br/>scorecard para comité]
    F --> I[Power BI<br/>monitoreo]
    G --> I
    E --> J[Diagnóstico de<br/>calibración por segmento]
    J --> I
```

## Resultados por fase

### 1–2. Datos y feature store (SQL)
- **Datos:** muestras de 50 000 préstamos por año de Freddie Mac, con 2.4 millones de registros mensuales de desempeño.
- **Default:** 90+ días de atraso, o cierre con pérdida (zero balance code 02/03/09) en los primeros 12 meses.
- **Feature store:** construido en DuckDB con SQL versionado (`sql/`). Incluye bandas de riesgo, *spread* de tasa frente a la cosecha, segunda hipoteca y concentración por estado.

### 3. Modelo de PD
- **Selección de variables:** WOE/IV con binning monótono; se descartan variables por IV, PSI y correlación.
- **Modelo final:** 4 variables con coeficientes de signo coherente: FICO, CLTV, DTI y número de deudores.
- **Discriminación:** Gini 0.654 → 0.627 out-of-time, una caída de solo el 4 % relativo.

![Curva ROC y estadístico KS](reports/figures/05_roc_ks.png)

### 4. Challenger y punto de corte
- **Challenger:** un LightGBM con SHAP **empata** out-of-time con la regresión logística (Gini 0.626 frente a 0.627; diferencia −0.001, IC [−0.017, 0.016]). Su Gini de 0.753 en entrenamiento era sobreajuste. Se queda la logística, que es interpretable y regulatoriamente más simple.
- **Punto de corte:** el óptimo económico (utilidad = margen − pérdida esperada) es **580**. El corte "de libro" en el punto de máximo KS (640) destruiría unos **35 M USD** de utilidad.

![Utilidad esperada según la tasa de aprobación](reports/figures/06_utilidad_vs_aprobacion.png)

### 5. LGD y Monte Carlo de pérdidas
- **LGD empírica:** 18 % con 39 cierres con pérdida. Se usa una LGD de diseño conservadora del 25 %.
- **Simulación:** 50 000 escenarios de un modelo de un factor (Vasicek, ρ = 0.15). Cada escenario sortea un "estado de la economía" común y, condicionado a él, los defaults de los 50 000 préstamos.
- **Resultados:** EL 20.4 M; VaR 99.9 % de 227.8 M; Expected Shortfall de 286.0 M. El capital simulado (207.4 M) valida la fórmula IRB de Basilea (201.3 M).
- **Lección clave:** con defaults independientes la ley de los grandes números aplana la distribución y el capital sería 30 veces menor. La correlación es la que crea la cola pesada.

![Distribución simulada de pérdidas de la cartera](reports/figures/07_distribucion_perdidas.png)

### 6. Scorecard en Excel
`excel/scorecard_comite.xlsx` incluye:
- parámetros editables;
- la tabla de puntos;
- un evaluador de clientes (score, PD, decisión, EL y utilidad);
- la sensibilidad del corte;
- una hoja de validación: 20 clientes sintéticos cuyo score de Excel coincide con el de Python con diferencia 0. Está verificado recalculando el libro en Excel.

### 7. Dashboard de monitoreo (Power BI)
Tiene cinco páginas: resumen de cartera, simulador de corte, pérdidas Monte Carlo, segmentos y salud del modelo (PSI, Gini, calibración por decil y por segmento). Los datos los genera `src/exportar_powerbi.py` y el paso a paso está en [`powerbi/GUIA_DASHBOARD.md`](powerbi/GUIA_DASHBOARD.md).

| Resumen | Simulador de corte |
|---|---|
| ![Resumen](reports/figures/dashboard/1_resumen.png) | ![Simulador](reports/figures/dashboard/2_simulador.png) |
| **Pérdidas Monte Carlo** | **Segmentos** |
| ![Pérdidas](reports/figures/dashboard/3_perdidas.png) | ![Segmentos](reports/figures/dashboard/4_segmentos.png) |

![Salud del modelo](reports/figures/dashboard/5_salud_modelo.png)

## Hallazgos de validación

Estos hallazgos se documentan tal como salieron, porque detectarlos es parte del trabajo de un validador.

1. **El archivo no coincide con su diccionario.** El diccionario oficial describe 32 campos de originación, pero la muestra trae 31 (falta `servicer_name`). El archivo de desempeño trae 35. Leerlo con el esquema del diccionario habría desplazado columnas en silencio, así que se detectó y se corrigió con validaciones de forma.
2. **Un modelo más complejo no siempre gana.** El LightGBM no mejora a la logística fuera de muestra.
3. **El corte por KS no es el corte de negocio.** Maximizar KS rechaza demasiado y destruye utilidad. El corte debe salir de la economía del producto.
4. **Drift en un segmento: 2+ deudores con FICO < 700.**
   - **El hallazgo.** La calibración global de 2024 es perfecta (O/E 1.00), pero el decil 8 queda corto: 49 defaults frente a 32 esperados (z = 2.98). Hosmer-Lemeshow da p = 0.003. Corrigiendo por mirar 10 deciles a la vez, la significancia baja a p ≈ 0.05.
   - **El origen.** El exceso viene de un segmento: **2 o más deudores con FICO < 700**, con **62 defaults frente a 31 esperados (O/E 2.0, z = 5.6)** en 2024, cuando en 2023 estaba calibrado (O/E 1.18). Si se recalibrara, la EL subiría un 12 % (+2.5 M).
   - **La revisión de datos** (notebook 08, sección 7) **descartó un artefacto:**
     - la codificación de `number_of_borrowers` no cambió;
     - la mezcla de FICO, CLTV y DTI del segmento es prácticamente igual;
     - el exceso no se concentra en un mes, un estado, un vendedor, un servicer ni en marcas de desastre o moratoria.
   - **Conclusión:** es un *drift* real de comportamiento, una interacción deudores × FICO que el modelo no tiene.
   - **Decisión:** monitorear sin cambiar el modelo, con un semáforo por segmento en el dashboard (`monitoreo_deudores_fico.csv`). Si la cosecha 2025 lo confirma, toca re-desarrollar con esa interacción.

## Limitaciones

- **El segmento descrito arriba** está mal calibrado en 2024 y solo se monitorea, no se corrige.
- **El corte de 580 gana poco:** frente a aprobar a todos, la ganancia es de solo ~0.7 M USD (148.4 M frente a 147.7 M). En una cartera *prime* como esta, el scorecard vale más para fijar precio y provisiones que para rechazar.
- **LGD empírica con solo 39 casos:** la incertidumbre es grande y por eso se usa una LGD de diseño del 25 %.
- **No hay *reject inference*:** solo se observan préstamos aprobados, así que el modelo nunca vio a los rechazados por Freddie Mac.
- **Horizonte de 12 meses:** la cosecha 2024 aún no completa su ventana de observación.
- **EAD constante:** se usa el saldo original sin amortización ni prepago.
- **ρ de Basilea no estimada:** la correlación de 0.15 es la regulatoria para hipotecas y no está calibrada con datos propios. El capital es muy sensible a ella (ver `reports/figures/07_sensibilidad_rho.png`).
- **Muestra de 50 000 préstamos por año:** las cifras de pérdida en USD corresponden a esa muestra, no a la cartera completa de Freddie Mac.

## Cómo reproducir

1. **Obtén los datos.** Regístrate gratis en el [Single-Family Loan-Level Dataset de Freddie Mac](https://www.freddiemac.com/research/datasets/sf-loanlevel-dataset) y descarga las muestras anuales de 2023 y 2024.
   - Colócalas en `data/raw/` como `sample_orig_AAAA.txt` (originación) y `sample_perf_AAAA.txt` (desempeño mensual; en la descarga se llama `sample_svcg_AAAA.txt`).
   - **Los datos no se incluyen en este repositorio.**
2. **Prepara el entorno** (probado con Python 3.14):
   ```bash
   python -m venv .venv
   .venv\Scripts\activate          # Windows  (Linux/Mac: source .venv/bin/activate)
   pip install -r requirements.txt
   ```
3. **Ejecuta los notebooks en orden:** `01_exploracion` → `02_variable_objetivo` → `03_feature_store` → `04_woe_iv` → `05_modelo_pd` → `06_challenger_corte` → `07_lgd_monte_carlo` → `08_diagnostico_calibracion`.
4. **Genera los entregables:**
   ```bash
   python -m src.generar_excel       # excel/scorecard_comite.xlsx
   python -m src.exportar_powerbi    # powerbi/data/*.csv (luego sigue powerbi/GUIA_DASHBOARD.md)
   ```

## Estructura del repositorio

```
sql/                  limpieza y feature store (DuckDB)
src/                  código reutilizable: lectura, WOE, métricas, scorecard, Monte Carlo, exportadores
notebooks/            01–08: exploración → objetivo → features → WOE/IV → modelo → challenger/corte → Monte Carlo → diagnóstico
models/               bins WOE, modelo logístico, challenger, scorecard y resumen de métricas
excel/                scorecard para el comité (con validación Excel = Python)
powerbi/              guía del dashboard (los CSV y el .pbix no se versionan)
reports/figures/      gráficos de validación y capturas del dashboard
docs/                 diccionario de datos
data/processed/       solo el resumen agregado del Monte Carlo (los datos a nivel préstamo no se versionan)
```

## Datos y términos de uso

Los datos provienen del **Single-Family Loan-Level Dataset de Freddie Mac** y se usan con fines **no comerciales** y educativos. Siguiendo sus términos, este repositorio **no redistribuye los datos**: no incluye archivos crudos ni procesados a nivel préstamo, identificadores de préstamo ni filas del dataset. Solo publica resultados agregados, gráficos y modelos de los que no se puede reconstruir el dataset. Para reproducir el trabajo, descarga los datos directamente de Freddie Mac. Este proyecto no está afiliado a Freddie Mac ni cuenta con su respaldo.

## Stack

Python (pandas, NumPy, SciPy, scikit-learn, LightGBM, SHAP, Matplotlib) · DuckDB/SQL · Jupyter · Excel (openpyxl) · Power BI (DAX) · Git

## Autor

**Angelo Enzo Alvarez Espinoza**, estudiante de Física en la Universidad Nacional Mayor de San Marcos (UNMSM). Mi experiencia en simulación computacional y métodos Monte Carlo (dinámica molecular con LAMMPS/OVITO) es la base del módulo de pérdidas de cartera.

LinkedIn: [Angelo Alvarez Espinoza](https://www.linkedin.com/in/angelo-alvarez-espinoza) · GitHub: [ENALVA1](https://github.com/ENALVA1)
