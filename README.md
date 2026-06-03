# PatrolPriority — QGIS Plugin

**Asignación Inteligente de Patrullaje para Jefes Operativos**

PatrolPriority genera un score de riesgo compuesto por distrito policial cruzando múltiples capas espaciales, con salida directamente orientada a la decisión: *¿dónde refuerzo patrullaje esta semana?*

---

## Capas soportadas

| Capa | Tipo | Requerida |
|---|---|---|
| Distritos policiales | Polígono | ✓ |
| Delitos históricos | Punto | ✓ |
| Alumbrado público | Polígono o Punto | Opcional |
| Transporte urbano | Punto (paradas) o Línea | Opcional |
| Cámaras de seguridad | Punto o Polígono (cobertura) | Opcional |

---

## Instalación

### Método 1 — Directamente en QGIS (recomendado)

1. Copiá la carpeta `PatrolPriority/` a tu directorio de plugins de QGIS:
   - **Windows:** `C:\Users\<usuario>\AppData\Roaming\QGIS\QGIS3\profiles\default\python\plugins\`
   - **Linux/Mac:** `~/.local/share/QGIS/QGIS3/profiles/default/python/plugins/`

2. Abrí QGIS → *Complementos → Administrar e instalar complementos*

3. Buscá "PatrolPriority" y activalo

### Dependencias opcionales

```bash
# Para exportación a Excel
pip install openpyxl

# Para exportación a PDF
pip install reportlab
```

En OSGeo4W Shell (Windows):
```
pip install openpyxl reportlab
```

---

## Uso rápido

### 1. Tab "Capas"
- Seleccioná la capa de **distritos policiales** (polígono) y el campo de población
- Seleccioná la capa de **delitos históricos** (puntos) y sus campos de fecha, hora y tipo
- Opcionalmente: agregá alumbrado, transporte y cámaras

### 2. Tab "Parámetros"
- Ajustá los **pesos** de cada factor según la prioridad operativa actual
  - *Ejemplo noche de fin de semana*: subí alumbrado + cámaras, bajá transporte
  - *Ejemplo fin de mes*: subí delitos históricos al máximo
- Activá filtro de **franja horaria** si querés analizar un turno específico
- Seleccioná **tipos de delito** específicos si aplica (robo, hurto, etc.)

### 3. Clic en "▶ Calcular Prioridades"

El análisis corre en background (no congela QGIS).

### 4. Tab "Resultados"
- Ranking completo con semáforo rojo/amarillo/verde
- Sub-scores por factor para entender qué impulsa cada sector
- Franjas horarias de mayor concentración

### 5. Tab "Exportar"
- **Excel**: tabla completa con todos los sub-scores, lista para el briefing
- **PDF**: informe con captura del mapa + ranking, para imprimir o compartir
- **Agregar capa**: genera una capa de polígonos coloreada por prioridad en QGIS

---

## Lógica del scoring

### Sub-scores (todos normalizados 0–1)

| Factor | Dirección | Lógica |
|---|---|---|
| Delitos | ↑ más delitos = mayor riesgo | Suma de eventos con decaimiento temporal |
| Alumbrado | ↓ menos cobertura = mayor riesgo | 1 − fracción de área iluminada |
| Transporte | ↑ más exposición = mayor riesgo | Densidad de paradas por km² |
| Población | ↑ más habitantes = amplificador | Normalización del campo poblacional |
| Cámaras | ↓ menos cobertura = mayor riesgo | 1 − fracción de área con cobertura |

### Score compuesto

```
score = w_crimes × sub_crimes
      + w_lighting × sub_lighting
      + w_transport × sub_transport
      + w_population × sub_population
      + w_cameras × sub_cameras
```

Los pesos se normalizan automáticamente para sumar 1.

### Clasificación de prioridad

| Score | Prioridad |
|---|---|
| ≥ 0.65 | 🔴 ALTA |
| ≥ 0.35 | 🟡 MEDIA |
| < 0.35 | 🟢 BAJA |

---

## Estructura de archivos

```
PatrolPriority/
├── __init__.py                  # Entry point QGIS
├── patrol_priority.py           # Plugin class + toolbar
├── patrol_priority_dialog.py    # UI principal (4 tabs)
├── scoring_engine.py            # Motor de cálculo
├── layer_utils.py               # Validación, CRS, capa resultado
├── temporal_analysis.py         # Análisis franjas horarias
├── report_exporter.py           # Excel y PDF
├── metadata.txt                 # Metadatos QGIS
└── icons/
    └── patrol_priority.svg      # Ícono toolbar
```

---

## Compatibilidad

- QGIS 3.16 o superior
- Python 3.6+
- Probado en QGIS 3.28 LTS y 3.36

---

## Créditos

Desarrollado para la Unidad de Análisis Delictivo — Córdoba, Argentina.
Basado en experiencia previa con los plugins **Crime Analyst** y **Crime Stats**.

---

## Extensiones futuras planificadas

- Integración con API de delitos en tiempo real
- Módulo de predicción ML (Random Forest por franja horaria)
- Exportación a formato geojson para dashboards web
- Comparación de rankings entre semanas
