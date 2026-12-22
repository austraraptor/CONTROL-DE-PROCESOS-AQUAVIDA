# CONTROL DE PROCESOS AQUAVIDA

Control estadístico de procesos – Embotelladora AquaVida S.A.C.

Material de apoyo del trabajo encargado del curso **Control Estadístico de Procesos**
(Facultad de Ingeniería Estadística e Informática, Universidad Nacional del Altiplano – Puno, 2026).

**Integrante:** David León Callohuanca Condori

Estudio de la línea de llenado de agua de mesa en botellas PET de 500 ml de una empresa simulada
de Puno. Los datos son **simulados** con el generador Mersenne Twister (MT19937, semilla 2026),
con parámetros realistas para una planta de unas 15 000 botellas por día.

## Variables

| Código | Variable | Unidad | Especificación | Gráfico de control |
|---|---|---|---|---|
| V1 | Volumen de llenado | ml | 500 ± 5 (495–505) | X-barra y R, EWMA |
| V2 | Presión del tanque de alimentación | bar | 1,50 ± 0,20 | I-MR |
| V3 | Velocidad de la línea | botellas/min | 20 ± 2 | I-MR |
| V4 | Botellas no conformes (defecto mayor) | proporción | meta ≤ 3 % | p (n variable) |
| V5 | Defectos menores de presentación (25 botellas) | n.º de defectos | — | c |

## Contenido

```
CONTROL-DE-PROCESOS-AQUAVIDA/
├── aquavida_cep.py              # genera los datos, gráficos, pruebas y capacidad
├── requirements.txt
├── datos/
│   ├── AquaVida_base_de_datos.xlsx      # base completa con diccionario de variables
│   ├── V1_volumen_botellas.csv          # 400 mediciones (80 subgrupos × 5 válvulas)
│   ├── V1_volumen_subgrupos.csv         # 80 subgrupos con media y rango
│   ├── V2_V3_presion_velocidad.csv      # 160 lecturas cada 30 minutos
│   ├── V4_V5_inspeccion_atributos.csv   # 80 inspecciones horarias
│   └── resultados.json                  # límites, pruebas y capacidad
└── figuras/                     # las 13 figuras del informe
```

Base de datos: **640 registros** (Fase I: días 1–3, subgrupos 1–48; Fase II: días 4–5, subgrupos 49–80).

## Cómo reproducir

```bash
pip install -r requirements.txt
python aquavida_cep.py
```

El script vuelve a crear la carpeta `datos/` (CSV y `resultados.json`) y la carpeta `figuras/`.
Como la semilla es fija, se obtienen exactamente los mismos datos y resultados del informe.

## Resultados principales

| Indicador | Fase I (depurada) | Fase II |
|---|---|---|
| Cpk del volumen | 0,64 (no capaz) | 1,20 (marginal; IC 95 %: 1,05–1,38) |
| Botellas fuera de 495–505 ml | 4,58 % (11 de 240) | 0 de 160 |
| Rango medio de los subgrupos | 5,40 ml | 2,93 ml |
