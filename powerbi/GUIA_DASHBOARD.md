# Guía: dashboard de riesgo de crédito en Power BI Desktop

Guía paso a paso para alguien que **empieza en Power BI**. Al final tendrás un archivo `powerbi/dashboard_riesgo.pbix` con 4 páginas:

1. Resumen ejecutivo
2. Riesgo por segmento y cosechas
3. Estabilidad y calibración del modelo
4. Pérdidas, capital y punto de corte

> **Requisito:** Power BI Desktop está instalado en esta laptop (`C:\Program Files\Microsoft Power BI Desktop\`). Es gratuito y solo existe para Windows.

---

## 0. Generar los datos

Desde la raíz del proyecto:

```powershell
.venv\Scripts\python -m src.exportar_powerbi
```

Esto crea `powerbi/data/` con 10 CSV (UTF-8, separador coma, punto decimal, fechas `AAAA-MM-DD`). La carpeta **no se sube a GitHub**, porque son datos a nivel préstamo derivados de Freddie Mac. Cualquiera puede regenerarla con el script.

| Archivo | Filas | Qué es | Grano (1 fila =) |
|---|---|---|---|
| `fact_prestamos.csv` | 99,661 | Préstamos 2023 y 2024: segmentos, score, PD, default, EAD, EL y decisión con corte 580 | un préstamo |
| `fact_cosechas.csv` | 212 | Default 90+ acumulado por cosecha trimestral (*vintage analysis*) | cosecha × mes de antigüedad |
| `dim_psi.csv` | 22 | PSI 2023→2024 de cada variable y del score, con semáforo | una variable |
| `psi_detalle.csv` | 80 | % de préstamos por tramo en 2023 y 2024 | variable × tramo |
| `fact_deciles.csv` | 20 | Calibración: PD media vs tasa observada | año × decil |
| `mc_distribucion.csv` | 240 | Histograma de pérdidas del Monte Carlo | modelo × bin de pérdida |
| `mc_resumen.csv` | 14 | EL, VaR, ES y capital por escenario de cálculo | un escenario |
| `curva_corte.csv` | 251 | Utilidad, aprobación y default de aprobados para cada corte de 500 a 750 | un corte |
| `metricas_modelo.csv` | 2 | Gini, KS y AUC del modelo | un año |
| `monitoreo_deudores_fico.csv` | 12 | Calibración por segmento deudores × FICO con semáforo (ver 6 bis) | año × segmento |

**Supuestos** (los mismos de los notebooks 06–07): corte oficial **580**, LGD de diseño **25 %**, margen neto anual **1 %**, EL = PD × LGD × EAD con EAD = saldo original.

---

## 1. Importar los CSV

1. Abre Power BI Desktop → **Informe en blanco**.
2. **Inicio → Obtener datos → Texto/CSV** → elige `powerbi/data/fact_prestamos.csv`.
3. En la vista previa revisa: *Origen del archivo* = `65001: Unicode (UTF-8)` y *Delimitador* = `Coma`. Pulsa **Transformar datos**, no "Cargar": así revisas antes los tipos de dato.
4. Repite el paso con los otros 8 CSV. Truco: en el editor de Power Query usa **Nuevo origen → Texto/CSV** para seguir agregando.

## 2. Revisar los tipos en Power Query

Power Query adivina los tipos con las primeras filas, y a veces se equivoca. Revisa cada tabla: el ícono a la izquierda del nombre de la columna indica el tipo.

| Columnas | Tipo correcto |
|---|---|
| `pd`, `el`, `ead`, `fico`, `cltv`, `dti`, `tasa_*`, `pct_*`, `psi`, `utilidad`, `EL`, `VaR_*`… | Número decimal |
| `vintage`, `score`, `banda_score`, `decil_pd`, `default_12m`, `aprobado`, `n_deudores`, `corte`, `decil`, `meses_desde_primer_pago` | Número entero |
| `mes_primer_pago`, `mes_originacion_aprox` | Fecha |
| `id_prestamo`, `estado`, `*_banda`, `proposito`, `ocupacion`, `canal`, `decision`, `cosecha`, `variable`, `semaforo`, `modelo` | Texto |

> ⚠️ **Problema típico en Perú y Latinoamérica.** Si tu Windows usa coma decimal, `0.0057` puede aparecer como `57` o como error. La solución: clic derecho en la columna → **Cambiar tipo → Usar configuración regional…** → *Número decimal* + *Inglés (Estados Unidos)*. Otra opción, para todo el archivo: **Archivo → Opciones → Configuración regional** del archivo actual = *Inglés (Estados Unidos)*.

Cuando todo esté bien: **Inicio → Cerrar y aplicar**.

## 3. Modelo de datos (esquema estrella)

Ve a la **vista de modelo** (tercer ícono de la barra izquierda).

**3.1 Dimensión de año.** Varias tablas tienen la columna `vintage`, así que conviene una tabla común para filtrarlas a la vez. **Modelado → Nueva tabla**:

```DAX
dim_vintage = DISTINCT ( UNION ( VALUES ( fact_prestamos[vintage] ), VALUES ( fact_deciles[vintage] ), VALUES ( metricas_modelo[vintage] ) ) )
```

**3.2 Relaciones.** Arrastra la columna de una tabla sobre la de la otra.

| Desde (lado 1) | Hacia (lado *) | Cardinalidad | Filtro |
|---|---|---|---|
| `dim_vintage[vintage]` | `fact_prestamos[vintage]` | 1 : * | Único |
| `dim_vintage[vintage]` | `fact_deciles[vintage]` | 1 : * | Único |
| `dim_vintage[vintage]` | `metricas_modelo[vintage]` | 1 : * | Único |
| `dim_psi[variable]` | `psi_detalle[variable]` | 1 : * | Único |

`fact_cosechas`, `mc_distribucion`, `mc_resumen` y `curva_corte` quedan **sueltas**. Están agregadas a otro grano (cosecha, escenario, corte) y no comparten llaves con los préstamos. Es normal en un modelo real.

```
                 ┌──────────────┐
                 │ dim_vintage  │
                 └──────┬───────┘
          ┌─────────────┼──────────────┐
          ▼             ▼              ▼
  fact_prestamos   fact_deciles   metricas_modelo

  dim_psi ──► psi_detalle        fact_cosechas   mc_distribucion   mc_resumen   curva_corte
```

**3.3 Orden de columnas.** Las bandas ya empiezan con número (`1. <660`, `2. 660-699`…), así que se ordenan solas. Para `cosecha` el orden alfabético (`2023-T1`…) también es el cronológico.

## 4. Medidas DAX

Crea una tabla vacía para agrupar las medidas: **Inicio → Especificar datos** → nómbrala `_Medidas` → Cargar. Luego, con esa tabla seleccionada, usa **Nueva medida** para cada una de las siguientes. Dales formato en la cinta **Herramientas de medición** (porcentaje, moneda, decimales).

```DAX
Préstamos = COUNTROWS ( fact_prestamos )

Defaults = SUM ( fact_prestamos[default_12m] )

Tasa de default = DIVIDE ( [Defaults], [Préstamos] )                 -- formato: % con 2 decimales

PD media = AVERAGE ( fact_prestamos[pd] )                            -- % con 2 decimales

EAD total = SUM ( fact_prestamos[ead] )                              -- moneda, sin decimales

EL total = SUM ( fact_prestamos[el] )                                -- moneda

EL % EAD = DIVIDE ( [EL total], [EAD total] )                        -- % con 3 decimales

Score medio = AVERAGE ( fact_prestamos[score] )

Tasa de aprobación (corte 580) = DIVIDE ( SUM ( fact_prestamos[aprobado] ), [Préstamos] )

Gini = MAX ( metricas_modelo[Gini] )                                 -- con el filtro de año
KS = MAX ( metricas_modelo[KS] )
AUC = MAX ( metricas_modelo[AUC] )
```

**¿Por qué el Gini viene de una tabla?** El Gini y el KS necesitan ordenar *todos* los préstamos por PD. Se pueden calcular en DAX, pero es lento y propenso a errores. La práctica habitual es calcularlos en el pipeline (Python) y mostrarlos en el dashboard.

### 4.1 Parámetro *what-if* del punto de corte

**Modelado → Nuevo parámetro → Rango numérico**: nombre `Corte`, mínimo 500, máximo 750, incremento 5, predeterminado 580, y marca *Agregar segmentación a esta página*. Power BI crea por dentro una tabla calculada como esta:

```DAX
Corte = GENERATESERIES ( 500, 750, 5 )
Valor de Corte = SELECTEDVALUE ( Corte[Corte], 580 )
```

Crea de la misma forma `LGD` (0.10 a 0.50, incremento 0.05, predeterminado 0.25) y `Margen` (0.005 a 0.02, incremento 0.0025, predeterminado 0.01). Las medidas que se mueven con los deslizadores:

```DAX
Tasa de aprobación (what-if) =
VAR c = [Valor de Corte]
RETURN DIVIDE ( CALCULATE ( [Préstamos], fact_prestamos[score] >= c ), [Préstamos] )

Default de aprobados (what-if) =
VAR c = [Valor de Corte]
RETURN CALCULATE ( [Tasa de default], fact_prestamos[score] >= c )

Utilidad esperada (what-if) =
VAR c = [Valor de Corte]
VAR lgd = [Valor de LGD]
VAR m = [Valor de Margen]
RETURN
    SUMX (
        FILTER ( fact_prestamos, fact_prestamos[score] >= c ),
        ( 1 - fact_prestamos[pd] ) * m * fact_prestamos[ead]       -- ingreso si no cae en default
            - fact_prestamos[pd] * lgd * fact_prestamos[ead]       -- pérdida esperada
    )

Utilidad vs aprobar todo (what-if) =
VAR todo = CALCULATE ( [Utilidad esperada (what-if)], Corte[Corte] = 500 )
RETURN [Utilidad esperada (what-if)] - todo
```

> Usa estas medidas con el filtro **vintage = 2024**: con ese filtro y los valores por defecto (580, 25 %, 1 %) la utilidad debe dar **148.43 M USD**, igual que `curva_corte.csv` y el Excel. **Esa es tu prueba de que el DAX está bien.**

### 4.2 Color por semáforo (PSI)

```DAX
Color PSI =
SWITCH ( SELECTEDVALUE ( dim_psi[semaforo] ),
    "Verde", "#2E7D32",
    "Ámbar", "#F9A825",
    "Rojo",  "#C62828" )
```

Para usarla: en el gráfico de barras ve a **Formato → Barras → Color → fx → Valor de campo → `Color PSI`**.

---

## 5. Las 4 páginas

Tamaño de página: **16:9**. Ponle a cada página un título en un cuadro de texto, con la pregunta que responde.

### Página 1 · Resumen ejecutivo: "¿Cómo está la cartera?"

```
┌────────────────────────────────────────────────────────────────────────────┐
│ Riesgo de crédito · Cartera hipotecaria          [Segmentación: vintage ▼] │
├──────────┬──────────┬──────────┬──────────┬──────────┬────────────────────┤
│Préstamos │EAD total │PD media  │Default   │EL total  │ Gini 2024          │
│ 49,818   │ $16.9 MM │ 0.57 %   │ 0.57 %   │ $20.3 M  │ 0.627              │
├──────────┴──────────┴──────────┴──────────┴──────────┴────────────────────┤
│ Distribución del score (columnas)    │ Tasa de default por banda de FICO   │
│ eje X: banda_score · Y: Préstamos    │ (barras) eje: fico_banda            │
│        ▂▃▅▇█▇▅▃▂                      │ 1.<660   ████████ 3.0 %             │
│      línea vertical = corte 580      │ 5.780+   ▏0.1 %                     │
├──────────────────────────────────────┴─────────────────────────────────────┤
│ Texto: "El modelo ordena bien (Gini 0.63 fuera de muestra) y está estable  │
│ (PSI 0.009). Con el corte 580 se aprueba el 98.6 % de la cartera 2024."    │
└────────────────────────────────────────────────────────────────────────────┘
```

* Tarjetas: `Préstamos`, `EAD total`, `PD media`, `Tasa de default`, `EL total`, `Gini`.
* Gráfico de columnas: eje `fact_prestamos[banda_score]`, valor `Préstamos`. Para la línea del corte usa **Analytics → Línea X constante = 580**.
* Gráfico de barras: eje `fico_banda`, valor `Tasa de default`.
* Segmentación de `dim_vintage[vintage]`.

### Página 2 · Riesgo por segmento y cosechas: "¿Dónde está el riesgo?"

```
┌───────────────────────────────────────────────────────────────────────────┐
│ Riesgo por segmento               [vintage ▼] [propósito ▼] [canal ▼]     │
├─────────────────────────────────────┬─────────────────────────────────────┤
│ Matriz FICO × CLTV (mapa de calor)  │ Curvas de cosecha (vintage)         │
│ filas fico_banda, columnas          │ X: meses_desde_primer_pago          │
│ cltv_banda, valor Tasa de default   │ Y: tasa_default_acumulada           │
│ (formato condicional: escala)       │ leyenda: cosecha                    │
├─────────────────────────────────────┼─────────────────────────────────────┤
│ Mapa o barras por estado            │ Tabla: propósito · ocupación ·      │
│ (Tasa de default, EAD)              │ Préstamos · PD media · Tasa default │
└─────────────────────────────────────┴─────────────────────────────────────┘
```

* **Matriz**: filas `fico_banda`, columnas `cltv_banda`, valores `Tasa de default`. Luego **Formato → Elementos de celda → Color de fondo → fx → Escala de colores** (blanco → rojo).
* **Curvas de cosecha**: gráfico de líneas con `fact_cosechas`. Una cosecha más reciente tiene menos meses de historia, por eso sus líneas son más cortas. Compara las curvas *al mismo mes*.
* **Estado**: el mapa necesita internet y a veces confunde códigos como "CA". Un gráfico de barras ordenado por tasa de default funciona igual de bien.

### Página 3 · Estabilidad y calibración: "¿Sigue funcionando el modelo?"

```
┌───────────────────────────────────────────────────────────────────────────┐
│ Salud del modelo                                          [vintage ▼]     │
├───────────┬───────────┬───────────┬───────────────────────────────────────┤
│ Gini 0.627│ KS 0.505  │ AUC 0.814 │ PSI score 0.009  ● Verde              │
├───────────┴───────────┴───────────┼───────────────────────────────────────┤
│ Calibración por decil             │ PSI por variable (barras, semáforo)   │
│ columnas: tasa_observada          │ original_interest_rate ███ 0.081 ●    │
│ línea:    pd_media                │ metodo_valuacion       █   0.020 ●    │
│ eje X: decil 1→10                 │ SCORE                  ▏   0.009 ●    │
├───────────────────────────────────┴───────────────────────────────────────┤
│ Tabla psi_detalle (al hacer clic en una variable): tramo · % 2023 · % 2024│
└───────────────────────────────────────────────────────────────────────────┘
```

* **Calibración**: gráfico de *columnas agrupadas y líneas* con `fact_deciles`, eje `decil`, columnas `tasa_observada` y línea `pd_media`. Ambas son tasas, así que usa **un solo eje Y**: en Formato, desactiva el eje secundario. Un eje doble es una de las formas más comunes de engañar con un gráfico.
* **PSI**: barras horizontales de `dim_psi`, eje `variable`, valor `psi`, color `Color PSI`. Agrega **líneas constantes en 0.10 y 0.25** (Analytics).
* Al hacer clic en una barra, la tabla `psi_detalle` se filtra sola gracias a la relación.

### Página 4 · Pérdidas, capital y punto de corte: "¿Cuánto podemos perder y dónde cortamos?"

```
┌───────────────────────────────────────────────────────────────────────────┐
│ Pérdidas y política de crédito                                            │
├───────────┬───────────┬───────────┬───────────┬───────────────────────────┤
│ EL 20.4 M │VaR99.9    │ES 99.9    │Capital    │ Capital IRB Basilea       │
│           │ 227.8 M   │ 286.0 M   │ 207.4 M   │ 201.3 M                   │
├───────────┴───────────┴───────────┴───────────┼───────────────────────────┤
│ Histograma de pérdidas Monte Carlo            │ Deslizadores:             │
│ X: perdida_centro_musd · Y: escenarios        │  Corte  [====|====] 580   │
│ leyenda: modelo (independiente vs Vasicek)    │  LGD    [==|======] 25 %  │
│ eje Y en escala LOGARÍTMICA                   │  Margen [===|=====] 1 %   │
├───────────────────────────────────────────────┼───────────────────────────┤
│ Curva utilidad vs corte (curva_corte)         │ Tarjetas what-if:         │
│ X: corte · Y: utilidad, línea en 580          │ Aprobación · Default apr. │
│                                               │ Utilidad · vs aprobar todo│
└───────────────────────────────────────────────┴───────────────────────────┘
```

* **Tarjetas del Monte Carlo**: crea medidas que filtren `mc_resumen`. Ejemplo:

  ```DAX
  VaR 99.9 Vasicek = CALCULATE ( MAX ( mc_resumen[VaR_99_9] ), mc_resumen[escenario] = "Vasicek (rho = 0.15)" )
  ```

  Usa el mismo patrón para `EL`, `ES_99_9`, `capital_economico` y `capital_irb`.
* **Histograma**: columnas agrupadas con `mc_distribucion`, eje `perdida_centro_musd` (tipo **continuo**), valor `escenarios`, leyenda `modelo`. En **Formato → Eje Y → Escala = Logarítmica**: así ves la cola, que es lo importante. Con escala lineal la cola es invisible.
* **Curva de corte**: gráfico de líneas con `curva_corte`, eje `corte`, valor `utilidad`. Es estática (LGD 25 %, margen 1 %). Las tarjetas what-if de al lado sí se mueven con los deslizadores y usan los préstamos de `fact_prestamos`, filtrados a vintage 2024.

---

## 6. Consejos de diseño

* **Una pregunta por página**, escrita en el título. Un comité lee el título y la primera tarjeta, y quizá nada más.
* **Máximo 6 tarjetas** arriba y **4 visuales** por página. Si no cabe, va a otra página.
* **Paleta sobria:** un color principal (azul `#257DE0`), uno de alerta (naranja `#F47230`) y gris para el resto. El rojo y el verde solo para semáforos, siempre con texto ("Verde", "Rojo") y no solo con color, porque cerca del 8 % de los hombres no distingue rojo de verde.
* **Formato de números:** tasas en % con 2 decimales y montos en millones (`$20.3 M`). En Formato de la tarjeta → *Unidades de visualización = Millones*.
* **Nada de gráficos de torta 3D ni de ejes Y dobles.**
* **Información sobre herramientas (tooltips):** agrega `Préstamos` y `EAD total` a los tooltips. Así cada barra dice cuántos casos la sostienen, y una tasa con 20 préstamos no se lee igual que una con 5,000.
* **Interacciones:** en **Formato → Editar interacciones**, decide qué visuales filtran a cuáles. Por ejemplo, el PSI no debería filtrar la calibración.

## 6 bis. Monitoreo de calibración por segmento

**Por qué existe.** El notebook 08 encontró que en la cosecha 2024 los préstamos con **2 o más deudores y FICO < 700** caen en default el **doble** de lo que predice el modelo (62 frente a 31.0, z = 5.6). La revisión de datos no encontró ningún artefacto: es un *drift* real. Se decidió **monitorear sin cambiar el modelo**. Este visual es ese monitoreo.

**Datos:** `powerbi/data/monitoreo_deudores_fico.csv` (12 filas: vintage × deudores (1 / 2+) × FICO (<700 / >=700 / Sin dato)). Columnas: `n`, `O` (defaults observados), `E` (esperados = Σ PD), `O_E`, `O_E_ic95_inf`, `O_E_ic95_sup`, `z` y `semaforo` (Verde |z| < 2, Ámbar 2–3, Rojo > 3).

**Importar:** Obtener datos → Texto/CSV → revisa los tipos (`O_E`, `z`, `E` como número decimal) → Cerrar y aplicar. Es una tabla suelta y no necesita relaciones. Si quieres que la segmentación de año la filtre, relaciónala con `dim_vintage[vintage]`.

**Visual recomendado (página "Salud del modelo"):**
1. **Gráfico de barras agrupadas:** eje `segmento`, valor `O_E` (promedio), leyenda `vintage`. Filtra `fico_grupo` ≠ "Sin dato" (son 4 a 14 préstamos por grupo y su IC no dice nada).
2. **Analytics → Línea constante en 1** (calibración perfecta: O = E), con etiqueta "O/E = 1".
3. **Barras de error** (Analytics → Barras de error): superior = `O_E_ic95_sup` e inferior = `O_E_ic95_inf`. Una barra cuyo intervalo no cruza la línea 1 es una desviación significativa.
4. **Color por semáforo:** crea una medida y úsala en Formato → Barras → Color → fx → Valor de campo:

```DAX
Color semáforo segmento =
SWITCH ( SELECTEDVALUE ( monitoreo_deudores_fico[semaforo] ),
    "Verde", "#2E7D32", "Ámbar", "#F9A825", "Rojo", "#C62828" )
```

5. Al lado pon una **matriz**: filas `segmento`, columnas `vintage`, valores `O`, `E`, `O_E` y `z`, con formato condicional del fondo de `z` por reglas (|z| < 2 verde, 2–3 ámbar, > 3 rojo).

**Valores de control** (si tu visual muestra otra cosa, revisa los tipos o la agregación):

| vintage | segmento | n | O | E | O/E | IC 95 % | z | semáforo |
|---|---|---|---|---|---|---|---|---|
| 2024 | 2+ deudores · FICO <700 | 3,619 | 62 | 30.98 | 2.00 | 1.53–2.57 | 5.61 | **Rojo** |
| 2024 | 2+ deudores · FICO >=700 | 19,355 | 28 | 29.29 | 0.96 | 0.64–1.38 | −0.24 | Verde |
| 2024 | 1 deudores · FICO <700 | 3,515 | 89 | 101.51 | 0.88 | 0.70–1.08 | −1.27 | Verde |
| 2024 | 1 deudores · FICO >=700 | 23,310 | 107 | 123.60 | 0.87 | 0.71–1.05 | −1.50 | Verde |
| 2023 | 2+ deudores · FICO <700 | 3,700 | 36 | 30.63 | 1.18 | 0.82–1.63 | 0.98 | Verde |

**Cómo leerlo en el comité:** "El modelo está calibrado en total (O/E 1.00 en 2024), pero un segmento, 2+ deudores con FICO bajo, está en rojo en la cosecha 2024. Lo estamos monitoreando. Si la cosecha 2025 lo confirma, re-desarrollamos con una interacción deudores × FICO."

## 7. Guardar y versionar

1. **Archivo → Guardar como** → `powerbi/dashboard_riesgo.pbix`.
2. El `.pbix` guarda una copia de los datos, y aquí son datos a nivel préstamo. Antes de subirlo a un repositorio **público**, mejor **no subas el .pbix**. Sube **capturas de cada página** a `reports/figures/` (Archivo → Exportar → PDF, o capturas de pantalla) y la medida de prueba: utilidad = 148.43 M.
3. Si quieres versionar el informe sin datos, Power BI tiene el formato **Proyecto de Power BI (.pbip)**: Archivo → Guardar como → *.pbip*. Guarda el modelo y las medidas como texto, ideal para git, y la caché de datos se puede excluir.

## 8. Cómo contarlo en una entrevista

> "Construí un dashboard de monitoreo con 4 vistas: la salud de la cartera, el riesgo por segmento con curvas de cosecha, la estabilidad del modelo (PSI y calibración por decil) y el capital económico de una simulación Monte Carlo. Incluye un parámetro *what-if* para que el comité de crédito vea en vivo cómo cambian la aprobación, la tasa de default y la utilidad al mover el punto de corte. El cálculo en DAX lo validé contra Python y Excel (148.43 M USD con el corte 580)."
