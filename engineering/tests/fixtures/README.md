# Fixtures de pruebas

Datos sintéticos y anonimizados para pruebas offline del módulo de ingeniería.

- `journals/Journal.2026-12-29T18.58.21.01.log`: eventos `Materials`, `EngineerProgress` y `Loadout` de la build de referencia `TA-27K` (materiales e ingenieros dorados). No contiene CMDR, FID, rutas locales, tokens ni datos personales.
- Los tests no usan red y copian la fixture a un directorio temporal antes de leerla.
