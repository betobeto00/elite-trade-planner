# Ingeniería — Krait Mk II `TA-27K` («Krait mk ii ingenieriz»)

> **Caso de referencia de la Guía de Ingeniería** (módulo anexo, ver [docs/ingenieria/README.md](ingenieria/README.md)). Este informe se conserva como caso dorado de pruebas: el módulo debe reproducir sus resultados (33 tipos de material faltantes, cadenas de desbloqueo y cifras) a partir de la misma build y snapshot.

- **Fecha:** 2026-12-29
- **Datos de la nave:** build activa más actualizada, facilitada por el comandante (sustituye al último `Loadout` del diario, donde la ingeniería estaba aplicada a medias).
- **Datos de materiales/ingenieros:** diarios locales de Elite Dangerous — último `Materials` `2026-12-29T18:58:21Z`, último `EngineerProgress` `2026-12-29T18:58:23Z`.
- **Fuente de recetas/requisitos:** EDEngineer `blueprints.json` (MIT) y `edfieldmanual.com` (verificado 2026-12-29).

---

## 1. Build objetivo

| Estadística | Valor |
|---|---|
| Masa vacía / llena | 765,58 t / 797,58 t |
| Combustible | 32 t |
| Velocidad / boost | 386 / 530 m/s |
| Rango de salto | 21,03 ly |
| Energía desplegada / disponible | 25,73 / 33,60 MW |
| Escudos / blindaje | 432,1 / 1784,2 |
| DPS ráfaga | 139,9 |
| Precio / recompra | 166.337.740 CR / 8.316.887 CR |

**Armas:**
- 3× `3C/F Multi-cannon` — Overcharged G5 (2× Auto Loader, 1× Corrosive Shell)
- 2× `2D/F Beam Laser` — Efficient G5 (Thermal Vent ×2)

**Utilidades:**
- 2× `0A Shield Booster` — Resistance Augmented G5 (Super Capacitor ×2)
- 1× `0I Heat Sink Launcher` — Ammo Capacity G1
- 1× `0I/T Point Defence` — Lightweight G5

---

## 2. Ingenieros necesarios para esta build

| Módulo | Blueprint | Ingeniero | Estado | Alternativa (Colonia) |
|---|---|---|---|---|
| 3× Multi-cañón | Overcharged G5 + Auto Loader / Corrosive Shell | **Tod "The Blaster" McQuinn** (Wolf 397) | Desbloqueado, **rango 3** → subir a **rango 5** | Marsha Hicks |
| 2× Láser de haz | Efficient G5 + Thermal Vent | **Broo Tarquin** (Muang) | **Bloqueado** | Mel Brandon |
| 2× Amplificador de escudo | Resistance Augmented G5 + Super Capacitor | **Didi Vatermann** (Leesti) | **Bloqueado** | Mel Brandon |
| Disipador de calor | Ammo Capacity G1 | **Ram Tah** (Meene) | **Bloqueado** | Petra Olmanova |
| Defensa puntual | Lightweight G5 | **Ram Tah** (Meene) | **Bloqueado** | Petra Olmanova |

> El rango del ingeniero es el que limita el grado: para aplicar G5 hay que estar en **rango 5** con ese ingeniero. Tod está en rango 3; The Dweller (necesario para la cadena de Ram Tah) está en rango 2.

### Cadenas de desbloqueo necesarias

#### Cadena A — para los láseres de haz: Liz Ryder → Hera Tani → Broo Tarquin
1. **Liz Ryder** — Eurybia, *Demolition Unlimited* (Makalu).
   - Descubrimiento: pública.
   - Requisito de encuentro: reputación **Cordial o superior** con *Eurybia Blue Mafia*.
   - Desbloqueo: entregar **200 Landmines**.
   - Sirve de puerta a Hera Tani (no se usa su ingeniería en esta build).
2. **Hera Tani** — Kuwemaki, *The Jet's Hole* (A 3 A).
   - Invitación: Liz Ryder en **grado 3 + 1/3 del grado 4**.
   - Requisito de encuentro: rango **Outsider o superior** en la Armada Imperial.
   - Desbloqueo: entregar **50 Kamitra Cigars** (raras; *Hammel Terminal*, Kamitra).
3. **Broo Tarquin** — Muang, *Broo's Legacy* (5 A).
   - Invitación: Hera Tani en **grado 3 + 1/3 del grado 4**.
   - Requisito de encuentro: rango de combate **Competent o superior**.
   - Desbloqueo: entregar **50 Fujin Tea** (raras; *Futen Spaceport*, Fujin).
   - Subir a **rango 5** para aplicar Efficient G5 + Thermal Vent.

#### Cadena B — para los amplificadores de escudo: (Tod McQuinn) → Selene Jean → Didi Vatermann
1. **Selene Jean** — Kuk, *Prospector's Rest* (B 3).
   - Invitación: **Tod McQuinn en grado 3 + 1/3 del grado 4** (ahora mismo está en rango 3 con 2% → subir).
   - Requisito de encuentro: **minar 500 t de mineral**.
   - Desbloqueo: entregar **10 t de Painite** (minado; conservar mientras se completa el requisito de 500 t).
2. **Didi Vatermann** — Leesti, *Vatermann LLC* (1 A).
   - Invitación: Selene Jean en **grado 3 + 1/3 del grado 4**.
   - Requisito de encuentro: rango de comercio **Merchant o superior**.
   - Desbloqueo: entregar **50 Lavian Brandy** (raras; *Lave Station*, Lave).
   - Subir a **rango 5** para aplicar Resistance Augmented G5 + Super Capacitor.

#### Cadena C — para Ram Tah: (The Dweller) → Lei Cheung → Ram Tah
1. **Lei Cheung** — Laksak, *Trader's Rest* (A 1).
   - Invitación: **The Dweller en grado 3 + 1/3 del grado 4** (ahora mismo está en rango 2 con 77% → subir).
   - Requisito de encuentro: haber comerciado en **50 mercados distintos o más**.
   - Desbloqueo: entregar **200 t de Gold** (comprando en mercado o minando; admite varios viajes).
2. **Ram Tah** — Meene, *Phoenix Base* (AB 5 D).
   - Invitación: Lei Cheung en **grado 3 + 1/3 del grado 4**.
   - Requisito de encuentro: rango de exploración **Surveyor o superior**.
   - Desbloqueo: entregar **50 Classified Scan Databanks** (tienes **12** → faltan **38**; se consiguen escaneando naves de transporte, puntos de interés o en el trader de datos).
   - Subir a **rango 5** para aplicar Point Defence Lightweight G5; para el Heat Sink (Ammo Capacity G1) basta con tenerlo desbloqueado.

### Materiales/datos que consumen los desbloqueos

| Desbloqueo | Ítem | Inventario actual | Faltan |
|---|---|---|---|
| Selene Jean | 10 Painite (minado) | 0 | **10** |
| Didi Vatermann | 50 Lavian Brandy | mercancía (no material) | **50** |
| Hera Tani | 50 Kamitra Cigars | mercancía | **50** |
| Broo Tarquin | 50 Fujin Tea | mercancía | **50** |
| Lei Cheung | 200 Gold | mercancía | **200** |
| Ram Tah | 50 Classified Scan Databanks | 12 | **38** |
| Liz Ryder | 200 Landmines | mercancía | **200** |

> Las mercancías (Landmines, cigars, tea, brandy, gold) no van al inventario de materiales: se compran/minan y se entregan en la base del ingeniero. Las raras suelen tener stock limitado por visita.

---

## 3. Materiales para la ingeniería de la build

### Supuestos de cálculo
- Tiradas con el ingeniero en **rango 5**: **G1 = 1, G2 = 2, G3 = 3, G4 = 4, G5 = 5 tiradas** (mecánica fija desde la actualización 18.08). Cada tirada consume la receta del grado correspondiente.
- Se cuentan **todos los grados desde G1** para cada módulo: el grado de la build es el objetivo y no se descuenta lo ya aplicado en la nave (el último `Loadout` del diario mostraba solo FSD G2 y un booster Thermal G1; el prototipo no modela grado inicial, mejora E8). En esta build se parte de cero en todos los módulos listados.
- Los experimentales se pagan **una vez por módulo**.
- **No incluye** el coste extra de subir rangos desde cero (las tiradas a rango bajo progresan menos), ni los materiales de desbloqueo de arriba. Es el mínimo una vez alcanzado el rango 5.
- Se puede acortar mucho en el **Material Trader** (misma categoría: 6:1 al subir de grado, 1:3 al bajar; entre categorías ×6).

### Materiales necesarios por blueprint

| Módulo(s) | Blueprint | Materiales necesarios (con rango 5) |
|---|---|---|
| 3× Multi-cañón | Overcharged G1–G5 | 18 Nickel, 15 Conductive Components, 9 Electrochemical Arrays, 12 Conductive Ceramics, 12 Polymer Capacitors, 12 Zinc, 15 Conductive Polymers, 15 Modified Embedded Firmware, 15 Zirconium |
| 2× Multi-cañón | Experimental Auto Loader | 8 Mechanical Equipment, 6 Mechanical Components, 6 High Density Composites |
| 1× Multi-cañón | Experimental Corrosive Shell | 5 Chemical Storage Units, 4 Precipitated Alloys, 3 Arsenic |
| 2× Láser de haz | Efficient G1–G5 | 6 Sulphur, 4 Heat Dispersion Plate, 6 Chromium, 6 Exceptional Scrambled Emission Data, 6 Heat Exchangers, 8 Heat Vanes, 8 Irregular Emission Data, 8 Selenium, 10 Cadmium, 10 Proto Heat Radiators, 10 Unexpected Emission Data |
| 2× Láser de haz | Experimental Thermal Vent | 10 Flawed Focus Crystals, 6 Conductive Polymers, 6 Precipitated Alloys |
| 2× Amplificador de escudo | Resistance Augmented G1–G5 | 12 Phosphorus, 10 Conductive Components, 6 Focus Crystals, 18 Conductive Ceramics, 8 Manganese, 18 Refined Focus Crystals, 10 Imperial Shielding |
| 2× Amplificador de escudo | Experimental Super Capacitor | 6 Untypical Shield Scans, 10 Compact Composites, 4 Cadmium |
| 1× Disipador de calor | Ammo Capacity G1 | 1 Mechanical Scrap, 1 Niobium, 1 Vanadium |
| 1× Defensa puntual | Lightweight G1–G5 | 1 Phosphorus, 5 Manganese, 5 Salvaged Alloys, 8 Conductive Ceramics, 4 Conductive Components, 4 Phase Alloys, 9 Proto Light Alloys, 5 Proto Radiolic Alloys |

### Faltantes (necesario − inventario actual)

**Raw:**
- Cat. 1: Niobio 1, Vanadio 1
- Cat. 2: Fósforo 13, Cromo 6
- Cat. 3: Manganeso 13, Azufre 6, Cadmio 14
- Cat. 4: Zinc 12, Selenio 8
- Cat. 5: Níquel 12
- Cat. 6: Arsénico 3
- Cat. 7: Zirconio 15

**Manufacturados:**
- Aleaciones: Proto Radiolic Alloys 5
- Capacitores: Matrices electroquímicas 9, Capacitores de polímero 12
- Químico: Unidades de almacenamiento químico 5
- Compuestos: Compuestos compactos 10
- Conductivo: Cerámicas conductivas 32, Componentes conductivos 27, Polímeros conductivos 18
- Cristales: Cristales de convergencia imperfectos (Flawed Focus Crystals) 1, Cristales de enfoque refinados 12
- Térmico: Intercambiadores de calor 3, Paletas térmicas 8, Radiadores de calor prototipo 10
- Componentes mecánicos: Equipo mecánico 8, Chatarra mecánica 1
- Escudos: Imperial Shielding 10
- Térmico (Thermic): Aleaciones de precipitación 4

**Encoded:**
- Datos de emisión: Datos de emisión codificados excepcionales 6, Datos de emisión irregulares 5, Datos de emisión inesperados 7
- Firmware: Firmware embebido modificado 15

### Ya cubiertos con el inventario actual (no hace falta farmear)
- Untypical Shield Scans (12 ≥ 6), Focus Crystals (21 ≥ 6), Heat Dispersion Plate (9 ≥ 4), High Density Composites (15 ≥ 6), Mechanical Components (6 = 6), Phase Alloys (24 ≥ 4), Proto Light Alloys (11 ≥ 9), Salvaged Alloys (6 ≥ 5).
- En total faltan **33 tipos de material** para esta build.

### Inventario actual (2026-12-29T18:58:21Z)
- **Raw:** Níquel 6.
- **Manufacturados:** Destilería química 6 · Cerámicas conductivas 6 · Sensores de escudo 33 · Cristales de enfoque 21 · Protoaleaciones ligeras 11 · Compuestos de alta densidad 15 · Compuestos de filamentos 12 · Red resistiva 3 · Escudos compuestos 15 · Emisor de escudos 27 · Aleaciones de fase 24 · Aleaciones templadas 3 · Emisor de escudos desgastado 16 · Placa de dispersión de calor 9 · Cableado de conducción caloríf. 3 · Conductores básicos 6 · Cerámicas resistentes al calor 6 · Aleaciones galvanizadas 12 · Cristales de convergencia imperfectos 9 · Aleaciones recuperadas 6 · Intercambiadores de calor 3 · Componentes mecánicos 6 · Cristales de enfoque refinados 6 · Aleaciones de precipitación 6 · Compuestos con patente 3 · Conductores conductivos 2 · Polímeros conductivos 3 · Manipuladores químicos 3 · Aleaciones térmicas 6.
- **Encoded:** Análisis de absorción de escudos inconsistente 6 · Datos de emisión descodificados 9 · Datos de escáner en bruto anómalos 3 · Telemetría de MDD anómala 12 · Ecos de estelas interrumpidas atípicos 10 · Escáner de escudos atípico 12 · Archivos de escáner no identificados 3 · Extrañas soluciones de estelas 3 · Trayectorias de hiperespacio excéntricas 11 · Datos de emisión irregulares 3 · Análisis de patrones de escudo aberrantes 9 · Datos de emisión inesperados 3 · Datos de frecuencias de escudo peculiares 3 · Compresión de datos de transmisiones anormal 3 · Datos de escáner clasificados 12.

---

## 4. Orden práctico

1. **Subir rangos de los ya desbloqueados:** Tod McQuinn a rango 5 (multi-cañones) y The Dweller a rango 3 + 1/3 (para que refiera a Lei Cheung). Felicity Farseer y Elvira Martuuk no se usan en esta build.
2. **Liz Ryder** (200 Landmines, Cordial+ con Eurybia Blue Mafia) → **Hera Tani** (Outsider imperial, 50 Kamitra Cigars) → **Broo Tarquin** (Competent, 50 Fujin Tea) → subir Broo a rango 5 → láseres de haz Efficient G5 + Thermal Vent.
3. **Selene Jean** (minar 500 t, 10 Painite minado, previa invitación de Tod a rango 3+1/3) → **Didi Vatermann** (Merchant, 50 Lavian Brandy) → subir Didi a rango 5 → amplificadores Resistance Augmented G5 + Super Capacitor.
4. **Lei Cheung** (50+ mercados, 200 Gold) → **Ram Tah** (Surveyor, 50 Classified Scan Databanks: faltan 38) → subir Ram Tah a rango 5 → defensa puntual Lightweight G5 y disipador Ammo Capacity G1.
5. **Trader de materiales** para completar los 33 faltantes; priorizar los VeryRare/G5 (Firmware embebido modificado 15, Imperial Shielding 10, Proto Heat Radiators 10, Proto Radiolic Alloys 5, Datos de emisión codificados excepcionales 6) y los Raw (Zirconio 15, Cadmio 14, Fósforo 13, Manganeso 13, Níquel 12, Zinc 12).

---

## 5. Notas

- Los grados de ingeniero de la build (G5/G1) son el objetivo final; la nave puede tener actualmente menos grados aplicados en el diario (el último `Loadout` mostraba solo FSD G2 y un booster Thermal G1).
- Si se añade ingeniería a otros módulos de la Krait (FSD, planta, propulsores, distribuidor, blindaje/HRP, escudo), hay que recalcular los faltantes: esta lista cubre únicamente armas y utilidades de la build facilitada.
- Alternativas en Colonia (Mel Brandon, Petra Olmanova) evitan las cadenas de la burbuja pero implican ~22.000 ly; no se recomiendan para esta build.
