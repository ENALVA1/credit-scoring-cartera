# Credit Scoring y Riesgo de Cartera Hipotecaria

> **¿A quién debe prestarle un banco y cuánto dinero debe guardar por si muchos clientes dejan de pagar?**
> Este proyecto responde esas dos preguntas con datos reales de 100 000 hipotecas de Estados Unidos.

## Qué construí

- **Un modelo que predice quién podría dejar de pagar.** A cada cliente le asigna una probabilidad de no pagar en los próximos 12 meses.
- **Una tabla de puntos, como un examen.** Cada característica del cliente suma puntos. Más puntos significa menos riesgo, y por debajo de 580 puntos el préstamo se rechaza. Está en Excel, lista para que un comité de crédito la use sin programar.
- **Un simulador de años malos.** Imagina 50 000 futuros posibles de la economía y calcula cuánto perdería el banco en cada uno.
- **Un tablero de control en Power BI** para vigilar que el modelo siga funcionando bien con el tiempo.

## Resultados en una línea

| Pregunta | Respuesta |
|---|---|
| ¿El modelo distingue bien a los clientes riesgosos? | Al comparar dos clientes, uno que pagó y otro que no, **identifica al riesgoso 8 de cada 10 veces**. Lo probé con un año de datos que el modelo nunca vio. |
| ¿Sigue funcionando con clientes nuevos? | Sí. Su rendimiento cae solo un 4 % de un año al siguiente. |
| ¿Cuánto se espera perder en un año normal? | **20 millones de USD** de una cartera de 16 900 millones (0.12 %). |
| ¿Y en un año muy malo, de esos que pasan 1 vez cada 1000 años? | Hasta **228 millones de USD**. El banco debe tener un colchón de **207 millones**. |
| ¿Por qué tanto más? | Porque en una crisis los clientes fallan **juntos**. Si cada cliente fuera independiente, el colchón sería **30 veces menor**. |

## La historia en 5 pasos

### 1. Ordenar los datos · *SQL*
Partí de dos archivos públicos de Freddie Mac: los datos de cada hipoteca al otorgarse y su historial de pagos mes a mes (2.4 millones de registros). Con SQL los limpié y armé una tabla por cliente con su perfil (puntaje de crédito, deuda frente a ingresos, cuánto del valor de la casa se financió) y si dejó de pagar o no.

![Cómo cambia el riesgo según cada variable](reports/figures/04_woe_top_variables.png)

### 2. Entrenar y validar el modelo · *Python y machine learning*
Entrené el modelo con las hipotecas de 2023 y lo examiné con las de 2024, como un examen con preguntas nuevas. Usa solo 4 datos del cliente: su puntaje de crédito, cuánto de la casa financió, cuánto de su ingreso se va en deudas y si hay uno o varios deudores. También probé un modelo más complejo (LightGBM) y no fue mejor, así que me quedé con el simple, que se puede explicar.

![Curva ROC y KS: qué tan bien separa el modelo a buenos y malos pagadores](reports/figures/05_roc_ks.png)

### 3. Convertirlo en una herramienta de negocio · *Excel*
Traduje el modelo a una tabla de puntos y elegí el punto de corte que **más ganancia** deja al banco: 580 puntos. El corte que recomiendan los libros (el de máxima separación estadística) habría rechazado a demasiada gente buena y costado unos 35 millones. El Excel calcula, para cualquier cliente, su puntaje, su riesgo, la decisión y la ganancia esperada.

![Ganancia esperada según cuántos clientes se aprueban](reports/figures/06_utilidad_vs_aprobacion.png)

### 4. Simular años malos · *Monte Carlo*
Simulé 50 000 escenarios de la economía. En cada uno, una "marea" común (la economía) sube o baja el riesgo de todos a la vez, y luego se sortea quién no paga. Así se ve la cola de la distribución: los años raros pero muy costosos. El resultado coincide con la fórmula que usan los reguladores bancarios (Basilea): 207 frente a 201 millones.

![Distribución simulada de pérdidas de la cartera](reports/figures/07_distribucion_perdidas.png)

### 5. Vigilarlo en el tiempo · *Power BI*
El tablero resume la cartera, permite mover el punto de corte y ver su efecto, muestra las pérdidas simuladas y alerta con un semáforo si el modelo empieza a fallar en algún grupo de clientes.

![Página de resumen del dashboard](reports/figures/dashboard/1_resumen.png)

## Lo que encontré

1. **Un grupo de clientes empezó a fallar el doble de lo previsto.** En general el modelo acierta: en 2024 esperaba 285 impagos y hubo 286. Pero en un grupo, los hogares con **dos o más deudores y puntaje de crédito bajo**, hubo 62 impagos donde esperaba 31.
   - Revisé si era un error de datos: un cambio en cómo se registra la información, un mes raro, un desastre natural, un banco concreto. No lo era.
   - Es un cambio real de comportamiento, así que propuse **vigilarlo con un semáforo** antes de rehacer el modelo, y rehacerlo si se repite en 2025.
2. **Los datos oficiales no coincidían con su propio manual.** El manual describe 32 columnas, pero el archivo trae 31 (y el de pagos, 35). Si no lo hubiera revisado, las columnas se habrían desplazado sin que nadie lo notara.
3. **Más complejo no es mejor.** El modelo de machine learning más sofisticado empató con el simple. Ganó el simple, porque se puede explicar a un comité y a un regulador.

## Mini glosario

| Término | En una frase |
|---|---|
| **Default (impago)** | El cliente lleva 3 meses o más sin pagar, o el préstamo se cerró con pérdida. |
| **PD (probabilidad de default)** | La probabilidad de que un cliente no pague en los próximos 12 meses. Es como el pronóstico de lluvia, pero para impagos. |
| **Gini / AUC** | Qué tan bien ordena el modelo de más a menos riesgoso. 0.5 es tirar una moneda; 1 es perfecto. Aquí: AUC 0.81. |
| **KS** | La máxima separación entre las curvas de buenos y malos pagadores. Cuanto más alto, mejor. |
| **PSI** | Mide si los clientes de hoy se parecen a los del año en que se entrenó el modelo. Menos de 0.10 significa estable; aquí, 0.009. |
| **Pérdida esperada** | Lo que se pierde en un año normal, en promedio. Es un costo del negocio, como el desgaste de una máquina. |
| **VaR 99.9 %** | La pérdida de un año muy malo: solo 1 de cada 1000 años sería peor. |
| **Capital económico** | El colchón para ese año muy malo: VaR menos la pérdida esperada. |

---

## Para el lector técnico

### Métricas

Cartera 2024: 50 000 préstamos, 16 900 M USD de exposición.

| Métrica | Valor |
|---|---|
| Gini out-of-time (IC 95 % bootstrap) | **0.627** [0.584 – 0.674] (entrenamiento 0.654) |
| KS out-of-time | **0.505** (entrenamiento 0.511) |
| AUC out-of-time | 0.814 (entrenamiento 0.827) |
| PSI del score 2023 → 2024 | 0.009 |
| Calibración global 2024 | O/E = 1.00 (286 observados frente a 285.5 esperados) |
| Scorecard | PDO 20, score 600 = odds 50:1, corte 580 (aprobación 98.6 %) |
| Challenger LightGBM | Gini OOT 0.626; diferencia −0.001, IC [−0.017, 0.016] |
| EL a 12 meses | 20.4 M USD |
| VaR 99.9 % / Expected Shortfall 99.9 % | 227.8 M / 286.0 M USD |
| Capital económico (VaR − EL) | 207.4 M USD (1.23 % de la EAD), frente a 201.3 M con la fórmula IRB |
| Capital con defaults independientes | 6.9 M USD (30 veces menos) |

### Arquitectura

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

### Metodología

- **Variable objetivo:** 90+ días de atraso, o cierre con pérdida (zero balance code 02/03/09), en los primeros 12 meses. Entrenamiento con la cosecha 2023 y prueba *out-of-time* con 2024.
- **Feature store:** en DuckDB con SQL versionado (`sql/`). Incluye bandas de riesgo, *spread* de tasa frente a la cosecha, segunda hipoteca y concentración por estado.
- **Selección de variables:** WOE/IV con binning monótono; se descartan variables por IV, PSI y correlación.
- **Modelo:** regresión logística sobre WOE con 4 variables (FICO, CLTV, DTI, número de deudores), todas con signo coherente. El challenger LightGBM se interpreta con SHAP.
- **Scorecard:** puntos = Offset/n − Factor·(α/n + β·WOE), redondeados. El corte se elige maximizando la utilidad esperada (margen 1 %, LGD de diseño 25 %), no el KS.
- **LGD:** empírica de 18 % con 39 cierres con pérdida; para el diseño se usa 25 %.
- **Monte Carlo:** modelo de un factor (Vasicek), ρ = 0.15 y 50 000 escenarios. PD condicional = Φ((Φ⁻¹(PD) − √ρ·Z)/√(1−ρ)). Incluye convergencia y sensibilidad a ρ.
- **Diagnóstico de calibración** (notebook 08):
  - **Pruebas:** p-valores exactos (Poisson-binomial), Hosmer-Lemeshow, corrección de Bonferroni y por "look-elsewhere" simulada.
  - **Descomposición por segmento:** el segmento 2+ deudores × FICO < 700 da O/E 2.00 y z 5.61 en 2024, cuando en 2023 daba O/E 1.18.
  - **Revisión de datos:** se compararon la codificación, la mezcla de clientes, los meses, los estados, los vendedores, los servicers, las marcas de desastre y los programas de asistencia, y se descartó un artefacto.
  - **Monitoreo:** `monitoreo_deudores_fico.csv`, semáforo por |z|.

| Resumen | Simulador de corte |
|---|---|
| ![Resumen](reports/figures/dashboard/1_resumen.png) | ![Simulador](reports/figures/dashboard/2_simulador.png) |
| **Pérdidas Monte Carlo** | **Segmentos** |
| ![Pérdidas](reports/figures/dashboard/3_perdidas.png) | ![Segmentos](reports/figures/dashboard/4_segmentos.png) |

![Salud del modelo](reports/figures/dashboard/5_salud_modelo.png)

### Limitaciones

- **El segmento 2+ deudores × FICO < 700** está mal calibrado en 2024. Si se recalibrara, la EL subiría un 12 % (+2.5 M). Por ahora solo se monitorea.
- **El corte de 580 gana poco:** frente a aprobar a todos, la ganancia es de solo ~0.7 M USD (148.4 M frente a 147.7 M). En una cartera *prime*, el scorecard aporta más al precio y a las provisiones que al rechazo.
- **LGD empírica con solo 39 casos:** la incertidumbre es grande y por eso se usa una LGD de diseño del 25 %.
- **No hay *reject inference*:** solo se observan préstamos aprobados.
- **Horizonte de 12 meses:** la cosecha 2024 aún no completa su ventana de observación.
- **EAD constante:** se usa el saldo original, sin amortización ni prepago.
- **ρ de Basilea no estimada:** la correlación de 0.15 es la regulatoria y no está calibrada con datos propios. El capital es muy sensible a ella (`reports/figures/07_sensibilidad_rho.png`).
- **Muestra de 50 000 préstamos por año:** las cifras en USD corresponden a esa muestra, no a la cartera completa de Freddie Mac.

### Cómo reproducir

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

### Estructura del repositorio

```
sql/                  limpieza y feature store (DuckDB)
src/                  código reutilizable: lectura, WOE, métricas, scorecard, Monte Carlo, exportadores
notebooks/            01–08: exploración → objetivo → features → WOE/IV → modelo → challenger/corte → Monte Carlo → diagnóstico
models/               bins WOE, modelo logístico, challenger, scorecard y resumen de métricas
excel/                scorecard para el comité (validado: Excel = Python en 20 clientes sintéticos)
powerbi/              guía del dashboard (los CSV y el .pbix no se versionan)
reports/figures/      gráficos de validación y capturas del dashboard
docs/                 diccionario de datos
data/processed/       solo el resumen agregado del Monte Carlo
```

### Datos y términos de uso

Los datos provienen del **Single-Family Loan-Level Dataset de Freddie Mac** y se usan con fines **no comerciales** y educativos. Siguiendo sus términos, este repositorio **no redistribuye los datos**: no incluye archivos crudos ni procesados a nivel préstamo, identificadores de préstamo ni filas del dataset. Solo publica resultados agregados, gráficos y modelos de los que no se puede reconstruir el dataset. Para reproducir el trabajo, descarga los datos directamente de Freddie Mac. Este proyecto no está afiliado a Freddie Mac ni cuenta con su respaldo.

### Stack

Python (pandas, NumPy, SciPy, scikit-learn, LightGBM, SHAP, Matplotlib) · DuckDB/SQL · Jupyter · Excel (openpyxl) · Power BI (DAX) · Git

## Autor

**Angelo Enzo Alvarez Espinoza**, estudiante de Física en la Universidad Nacional Mayor de San Marcos (UNMSM). Vengo de la simulación computacional: uso métodos Monte Carlo en dinámica molecular (LAMMPS/OVITO), y esa experiencia es la base del simulador de pérdidas de este proyecto.

LinkedIn: [Angelo Alvarez Espinoza](https://www.linkedin.com/in/angelo-alvarez-espinoza) · GitHub: [ENALVA1](https://github.com/ENALVA1)
