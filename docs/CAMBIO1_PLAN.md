# Cambio 1: Additional Reference restringida y Cierre de bancos. Plan (Paso 0)

Fecha: 2026-12-15. Base: commit 90f6149 (Fase 8, versión 0.9.0). No se cambió código en este paso.

## 1. Archivos y módulos que se tocarán

### Modelos y migraciones

| Archivo | Cambio |
|---|---|
| `app/models/catalogos.py` | `CatLob.codigo_cierre`. En `CatReferenciaAdicional`: `lob_codigo`, `numero_b`, `es_extraordinario`, `sufijo_extraordinario`, `estado`, `origen`, `nota`, `creado_por_id`, `cerrado_en` y `cerrado_por_id`. Checks de `estado` y `origen`, y el check «origen = historico o periodo no nulo». Índice `(periodo, lob_codigo)` |
| `app/models/movimientos.py` | `Asignacion.lob_asignado_en`, `lob_asignado_por_id`, `ref_asignada_en` y `ref_asignada_por_id`. Índice `(lob_id, referencia_adicional_id)` |
| `migrations/versions/0002_cierre_bancos.py` (nuevo) | Esquema, migración de datos (normalizar, interpretar con la expresión regular, unir duplicados, semilla de `codigo_cierre`) y `downgrade` completo |
| `seeds/roles_permisos.py` | Permisos `referencia_adicional.editar`, `cierres.ver` y `cierres.administrar` (pasan de 16 a 19). Se ajusta la descripción de `asignaciones.editar`, que ya no incluye la referencia adicional |
| `seeds/catalogos_desde_excel.py` y `scripts/sembrar_catalogos.py` | Las referencias se siembran como históricas cerradas e interpretadas. `codigo_cierre` sale del prefijo histórico de cada LoB en la hoja CC |
| `app/services/referencias.py` (nuevo) | Funciones puras compartidas por la migración, las semillas y la importación: normalizar, interpretar (la expresión regular de la sección 4), formar la referencia (V5) y deducir el código de cada LoB |

### Configuración

`app/config.py` (`SUFIJO_EXTRAORDINARIO`, `CIERRE_MAX_LOTE`), `.env.example`, `docker/docker-compose.yml`, `tests/conftest.py` y `tests/unit/test_config.py`.

### Servicios

| Archivo | Cambio |
|---|---|
| `app/services/auth_service.py` | `exigir_reautenticacion(usuario, contraseña)` reemplaza a `confirmar_identidad`. Los fallos cuentan para el bloqueo de B10.2 y se auditan como REAUTH_FAIL. Todas las acciones que ya pedían contraseña (usuarios, reemplazo del histórico, eliminar y restaurar) pasan a usarla |
| `app/services/validacion.py` | Se reutiliza `motivo` (10 a 300). Nueva `exigir_permiso_referencia`, con la regla R1: 403 si el valor cambia y se ignora si es igual |
| `app/services/registro_service.py` | La clasificación ya no escribe la referencia ni sin comprobante para quien no tenga el permiso. Nuevo `cambiar_referencia` individual (asignar, cambiar, quitar, marcar y desmarcar sin comprobante). R5 en `editar_banco` y `eliminar`. `lob_asignado_*` cuando cambia la LoB |
| `app/services/separacion_service.py` | R1 y R4: las partes heredan la referencia, se valida el código de cierre por parte, solo el administrador separa con contraseña y motivo, con el cierre abierto. `lob_asignado_*` y `ref_asignada_*` en partes nuevas o cambiadas |
| `app/services/comentarios_service.py` | Sin cambios de lógica. Se agrega a la prueba de R2: la ruta ignora los campos protegidos |
| `app/services/cierres_service.py` (nuevo) | Proponer número B, crear, asignar en lote, agregar a uno abierto, quitar, cerrar y reabrir. Incluye candidatos, conteos del periodo, totales por referencia, línea y mes, y bloqueos `cierre:<código>`. V1 a V13 y auditoría |
| `app/services/cargas_service.py` | Generalizar `tomar_bloqueo` y `liberar_bloqueo` a un nombre de bloqueo cualquiera. La carga histórica crea las referencias nuevas como históricas cerradas (R8) |
| `app/services/movimientos_service.py` | Filtros nuevos (referencia múltiple, periodo, línea y estado del cierre, sin cierre, extraordinario). `totales(...)` con una agregación SQL sobre todo el resultado (N, neta, positivos y negativos). Columnas opcionales de asignación |
| `app/services/catalogos_service.py` | Editar `codigo_cierre`. `cat_referencia_adicional` queda de solo lectura. Se retira `generar_mes` (ver contradicción C1) |
| `app/services/auditoria_service.py` | Las 12 acciones nuevas de la sección 8 con su texto en español |

### Rutas y plantillas

| Archivo | Cambio |
|---|---|
| `app/routers/edicion.py` | R1 en clasificación, separación y comentarios. Nueva ruta para cambiar la referencia de una asignación. Contraseña y motivo en banco y eliminar cuando aplique |
| `app/routers/cierres.py` (nuevo) | `/cierres` (resumen), `/cierres/asignar` (asistente), `/cierres/{id}` (detalle), acciones POST y `/cierres/exportar` |
| `app/routers/registros.py`, `app/routers/catalogos.py`, `app/plantillas.py` (enlace Cierre de bancos con `cierres.ver`) y `app/main.py` | Ajustes para lo anterior |
| `app/templates/cierres/` (nuevo) | `index.html`, `asistente.html`, `_candidatos.html`, `detalle.html` |
| `app/templates/registros/` | `_detalle.html` y `_separacion.html` (texto con candado para analista y lectura; ventana Cambiar para el administrador), `lista.html` (filtros, barra de totales y columnas) y `_celda.html` |
| `app/templates/catalogos/index.html` | Columna `codigo_cierre` y referencias de solo lectura |
| `app/static/js/cierre_asistente.js` (nuevo) | Contador fijo de selección, referencia propuesta en vivo y selección de todo lo filtrado con excluidos. Sin código en línea, por la CSP |
| `app/static/js/separacion.js` y `app/static/css/app.css` | Ajustes de la separación y estilos nuevos |

### Importadores y exportador

- `app/importers/historica.py`: la creación de valores nuevos de Additional Reference pasa por `referencias.interpretar` y los crea con origen historico y estado cerrado (R8).
- `app/importers/limpieza.py`: la referencia se normaliza a mayúsculas con espacios colapsados antes de compararla.
- `app/exporters/excel_cc.py`: sin cambios en la hoja CC. Nuevo `app/exporters/excel_cierre.py` con la hoja Resumen y la hoja Registros (formato CC, reutilizando `excel_cc`).

### Pruebas

| Pruebas | Cambio |
|---|---|
| Nuevas | `tests/unit/test_referencias.py` (formato e interpretación, P28 y P35 sintética), `tests/integration/test_migracion_cierres.py` (P35 y reversión), `test_referencia_permisos.py` (P26 y P27), `test_cierres_servicio.py` (P28, P29, P30, P32, P33, P34 y P36), `test_cierres_web.py` (P31 y P39) y `tests/rendimiento/test_p37.py` |
| Adaptadas | `test_guia_anonima.py` (P03 y P04: los 17 valores quedan históricos cerrados, conteos iguales, P35 con la guía anonimizada) |
| Adaptadas | `test_separacion.py` (P15 y S8: el analista ya no elige referencia; S8 se prueba como administrador) |
| Adaptadas | `test_edicion_registro.py` (la clasificación del analista no toca la referencia; banco y eliminar con referencia) |
| Adaptadas | `test_permisos.py` (rutas nuevas y sustitución de `{cierre_id}`), `tests/unit/test_roles_permisos.py` (19 permisos y la matriz) y `test_catalogos.py` (sin Generar mes; codigo_cierre) |
| Adaptadas | `test_usuarios_web.py`, `test_cargas_web.py` y `test_seguridad.py` (la reautenticación cuenta fallos) y `test_p22_cobertura.py`, que obliga a probar cada acción nueva |
| Adaptadas | `tests/rendimiento/test_p25.py` y `scripts/datos_demo.py` (datos con cierres) |

## 2. Orden de trabajo

Cada paso termina con pruebas en SQLite y PostgreSQL, ruff, CHANGELOG, «Qué verificar tú» y espera de «continuar».

1. **CR-1**: `referencias.py` con pruebas unitarias, modelo, migración 0002 con datos y reversión, permisos, configuración y semilla de `codigo_cierre`. Ajuste de la importación histórica (R8) para que P03 y P04 sigan iguales. Acepta con P35 y P40 en SQLite y PostgreSQL; `alembic downgrade` a 0001 y `upgrade` de nuevo sin pérdida.
2. **CR-2**: `exigir_reautenticacion`, R1 a R8 en servicios y rutas, cambio individual de la referencia en el panel, candado de solo lectura. Acepta con P26, P27, P32 y P33.
3. **CR-3**: `cierres_service` completo con bloqueos y V1 a V13, más auditoría en lote. Acepta con P28, P29, P30, P34 y P36.
4. **CR-4**: pantallas Cierre de bancos, asistente y detalle; Registros (filtros, totales y columnas); Catálogos; exportación del cierre. Acepta con P31, P37 y P39.
5. **CR-5**: regresión completa en los dos motores, README, DECISIONES y SEGURIDAD (filas nuevas para las acciones protegidas). Acepta con P38 y P40.

## 3. Contradicciones y puntos a decidir

Las marcadas con **Propuesta** las aplicaré así salvo que digas otra cosa. Ninguna bloquea CR-1.

| # | Tema | Qué encontré | Propuesta |
|---|---|---|---|
| C1 | Generar mes en Catálogos | En la Fase 8, por tu decisión del 2026-12-15, el administrador crea «LoB MM-AA» desde Catálogos. La sección 7.6 deja `cat_referencia_adicional` de solo lectura, y esos valores no tienen número B | Se retiran el botón y la ruta. Los valores que ya hayas generado en tu base se migran como históricos cerrados sin estructura (no coinciden con la expresión regular). No se borran, porque los catálogos no se borran |
| C2 | Unicidad de (código, número B) | `test_portabilidad` (B4) prohíbe UNIQUE sobre columnas que admiten nulos, y `lob_codigo` y `numero_b` son nulos en las históricas. Además, entre las históricas podría haber pares repetidos que ya existen | Sin restricción en la base. La unicidad se garantiza en el servicio, bajo el bloqueo `cierre:<código>` y revalidando dentro de la transacción (V9). Si hay históricas repetidas, se conservan y el consecutivo propuesto sigue siendo el máximo más uno |
| C3 | Índice `asignaciones(referencia_adicional_id)` | Ya existe desde la migración 0001 | Solo se agregan los otros dos índices |
| C4 | `es_extraordinario` en la migración | La sección 4 lo marca solo si el sufijo es igual a SUFIJO_EXTRAORDINARIO. Eso deja «CPE B91 12-26 EXT - 1» como no extraordinario, aunque la sección 3 lo pone como ejemplo de extraordinario y dice que no se asuma EXT | `sufijo_extraordinario` guarda siempre el sufijo leído. `es_extraordinario` es verdadero cuando hay sufijo y empieza con SUFIJO_EXTRAORDINARIO (EXT, EXT - 1, EXT - 2). Otro sufijo histórico queda guardado, pero no extraordinario |
| C5 | Reautenticación y bloqueo | R6 hace que los fallos cuenten para el bloqueo de 15 minutos. Hoy `confirmar_identidad` no cuenta los fallos. Con 5 errores el administrador quedaría fuera del sistema, también del inicio de sesión | Así lo aplico, porque es lo que pide R6, y también a las acciones que ya pedían contraseña (usuarios, reemplazo del histórico, eliminar y restaurar), para que haya un único servicio |
| C6 | 403 de R1 frente al patrón de edición | Con HTMX, los errores de edición responden 200 con el panel (decisión de la Fase 6). R1 pide 403 | 403 con el mensaje exacto. HTMX se configura para mostrar ese mensaje en el panel |
| C7 | Totales del cierre «se recalculan» (R5 y P33) | No hay totales guardados: todo se calcula con una agregación al consultar | Sin columnas de totales. Recalcular significa que la siguiente consulta ya refleja el cambio, y P33 lo comprueba contra una consulta de control |
| C8 | Separación y referencia | La separación reemplaza todas las partes del movimiento a la vez (S1 a S13). R4 habla de «una asignación con referencia» | Si cualquier parte del movimiento tiene referencia o sin comprobante, toda la separación queda reservada al administrador, con contraseña, motivo y todos sus cierres abiertos |
| C9 | Semilla de `codigo_cierre` | Los ejemplos NR y ART PAR no están en la lista oficial de 58 LoB. Una LoB podría tener referencias con dos prefijos distintos | Se toma el prefijo más frecuente de esa LoB (si empatan, el primero en orden alfabético). Si no hay ninguno, la LoB en mayúsculas. Queda anotado en DECISIONES |
| C10 | P35 con la guía | Solo tu equipo tiene `tests/fixtures/guia_anonima.xlsx`, que conserva los catálogos. Yo no puedo ver los 17 valores reales | En mi entorno, P35 corre con 17 valores sintéticos de la misma forma (13 completos, 3 sin mes y 1 sin estructura). La versión con la guía anonimizada corre en tu equipo |
| C11 | Reemplazar el histórico | El reemplazo borra movimientos y asignaciones. Los cierres creados en Cierre de bancos quedarían sin registros | Se permite igual (ya exige contraseña y la palabra REEMPLAZAR). Un aviso en la vista previa con los cierres que quedarían vacíos queda como TODO, porque el cambio no lo pide |
| C12 | Efecto en el trabajo del analista | Como Applied depende de la referencia o de sin comprobante, el analista ya no podrá dejar un registro como Applied: solo identifica la LoB y el administrador concilia en el cierre | No es una contradicción, es la consecuencia del cambio. Te lo señalo para que lo confirmes con el equipo |
| C13 | `lob_asignado_en` en cargas | La carga histórica trae la LoB ya puesta. La sección 4 deja nulos los históricos de la migración | La carga histórica también deja `lob_asignado_en` nulo; esos registros aparecen como «otros pendientes» con el interruptor. Las cargas diarias no traen LoB |

## 4. Riesgos

- La migración de datos usa SQL portable y lee y escribe por lotes de id, sin UPDATE con subconsulta sobre la misma tabla. Se prueba en SQLite y PostgreSQL, y también su reversión.
- El asistente con 5000 filas seleccionables se pagina en el servidor. «Seleccionar todo lo filtrado» viaja como filtro más excluidos y no como 5000 id.
