# CashControl — Sistema de Seguimiento de Cash (Bancos)

Aplicación web interna para dar seguimiento al cash que llega a las cuentas bancarias.
Hecha con Python 3.12+, FastAPI, SQLAlchemy 2, Alembic, Jinja2, HTMX y Pico.css.

Estado actual: **Fase 8** (catálogos, auditoría, endurecimiento y Docker). Todas las pantallas
están completas: Tablero, Registros con su panel, Cargas, Usuarios, Catálogos, Auditoría y Mi
cuenta. Para producción hay imagen de Docker con PostgreSQL y HTTPS (ver Despliegue con Docker).

## Requisitos

- Python 3.12 o superior (en Windows probado con Python 3.13; el comando `python` debe apuntar a esa versión).
- Git.

Comprueba tu versión de Python:

PowerShell (Windows):
```powershell
python --version
```

bash (macOS o Linux):
```bash
python3 --version
```

## Instalación

Todos los comandos se ejecutan en la carpeta del proyecto (`CashControl`).

### 1. Crear el entorno virtual e instalar dependencias

CMD (Windows):
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
```

bash (macOS o Linux):
```bash
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.lock
```

### 2. Crear el archivo .env

Copia el ejemplo y cambia `SECRET_KEY` por una llave aleatoria.

PowerShell (Windows):
```powershell
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
```

bash (macOS o Linux):
```bash
cp .env.example .env
.venv/bin/python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Abre `.env` y pega la llave generada en `SECRET_KEY=`. Ajusta `APP_TIMEZONE` a tu zona horaria
(por ejemplo `America/Mexico_City`).

### 3. Arrancar la aplicación

PowerShell (Windows):
```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

bash (macOS o Linux):
```bash
.venv/bin/python -m uvicorn app.main:app --reload
```

Abre http://127.0.0.1:8000/salud y debes ver `{"estado":"ok"}`. Para entrar al sistema abre
http://127.0.0.1:8000/login con el administrador que creaste con `scripts.crear_admin`.

## Diseño

Los colores y medidas están en variables CSS al inicio de `app/static/css/app.css` (paleta de la
plantilla de reportes: azul petróleo, turquesa e índigo sobre fondos claros). Para ajustar un
color se cambia ahí y en ningún otro lugar. Los colores de estado (Applied, Unapplied,
Unallocated) no cambian y siempre van con su texto. La interfaz usa siempre el tema claro.

## Usuarios y seguridad

- Tres roles: administrador de bancos, analista y lectura. Cada ruta verifica permisos, no nombres
  de rol (matriz de B9 en `seeds/roles_permisos.py`).
- El administrador crea usuarios en **Usuarios > Nuevo usuario**. El sistema genera una contraseña
  temporal que se muestra una sola vez; el usuario debe cambiarla al entrar.
- Crear, activar o desactivar usuarios y restablecer contraseñas pide volver a escribir tu contraseña.
- Tras 5 contraseñas incorrectas la cuenta se bloquea 15 minutos. La sesión caduca tras 30 minutos
  sin uso (`SESION_INACTIVIDAD_MIN`) y siempre a las 12 horas.
- En **Mi cuenta** ves tus sesiones activas y puedes cerrarlas.
- No hay recuperación de contraseña: el administrador la restablece.

## Tablero y Registros

- **Tablero** (`/`): total de registros activos y seis tarjetas de pendientes (Sin comentario,
  Por confirmar, Sin clasificar, Sin Additional Reference, Seguimiento vencido y Con revisión
  pendiente), cada una con su cifra, una barra con el porcentaje del total y el enlace a
  Registros ya filtrado. Debajo, la barra **Registros por estado** (Applied, Unapplied,
  Unallocated, con cifra y porcentaje), tu actividad reciente y los últimos cambios de todos.
- **Registros** (`/registros`): una fila por asignación con Estado, Días, Banding, Comentario
  obligatorio y Separación de cuentas calculados al consultar (B8.1). Los filtros, el orden, la
  página y las columnas elegidas quedan en la URL, así que puedes guardarla o compartirla.
  - Siempre a la vista: **Amount** y **Separación de cuentas** (importe exacto, con o sin signo;
    acepta 1234.56, 1,234.56 o $1,234.56), **Post Date del / al** (para un día, la misma fecha
    en los dos) y **LoB** (varias, con búsqueda).
  - En desplegables que no empujan la tabla: **Más filtros** (texto, Account, Prima, Estado,
    Confirmado, Por confirmar, Requiere revisión, eliminados), **Comentarios** (Status, Owner,
    Sin comentario, Seguimiento vencido), **Cierre de bancos** y **Columnas**. Cada uno muestra
    cuántos filtros tiene activos.
  - Columnas por defecto, en este orden: ID, Prima, LoB, Reference, Additional Reference, Post
    Date, Amount, Separación de cuentas, Policy Number, Insured, Estado, Confirmado, Último
    comentario y Última modificación. Account, Días, Banding, Comentario obligatorio y las demás
    se agregan desde **Columnas**.
- Al hacer clic en el ID se abre el panel lateral con las pestañas **Detalle**, **Separación**,
  **Comentarios** e **Historial** (ver abajo).
- Los días se cuentan con la fecha de hoy en `APP_TIMEZONE`, y las horas se muestran en esa zona.

### Datos de demostración

Solo con `ENTORNO=desarrollo` (en producción el script no hace nada). Necesita los catálogos
sembrados y, para crear comentarios, al menos un usuario.

PowerShell (Windows):
```powershell
.\.venv\Scripts\python.exe -m scripts.datos_demo
.\.venv\Scripts\python.exe -m scripts.datos_demo --reemplazar --cantidad 2000 --semilla 7
```

bash (macOS o Linux):
```bash
.venv/bin/python -m scripts.datos_demo
.venv/bin/python -m scripts.datos_demo --reemplazar --cantidad 2000 --semilla 7
```

Crea 2000 asignaciones inventadas (unos 1800 movimientos, algunos divididos en 2 o 3 partes) con
`hash_clave` que empieza por `DEMO-`. `--reemplazar` borra antes los datos demo; nunca toca otros
registros.

## Clasificar, separar y comentar

Todo se hace desde el panel del registro. El servidor valida cada regla; la pantalla solo ayuda.
Cada cambio queda en la pestaña **Historial** (la ven todos los roles) con antes y después.

- **Detalle**:
  - **Clasificar** (analista y administrador): LoB, Prima, Policy Number e Insured. Si el
    registro ya tiene Additional Reference, la LoB nueva debe tener el mismo código de cierre.
  - **Additional Reference y Sin comprobante** (Cambio 1): el analista y lectura los ven como
    texto con candado 🔒. Solo el administrador los cambia con **Cambiar Additional Reference**:
    elige un cierre abierto cuyo código coincida con el de la LoB del registro, o **(ninguna:
    quitar)**, o marca Sin comprobante (no ambos). Siempre pide tu contraseña; cambiar, quitar o
    desmarcar pide además un motivo de 10 a 300 caracteres. Un cierre cerrado no se toca.
    Cualquier otro intento de cambiar estos campos responde 403 con «Solo el administrador de
    bancos puede modificar Additional Reference.».
  - **Contraseña para confirmar**: cada acción que la pide cuenta los errores. Al quinto error el
    usuario queda bloqueado 15 minutos y se cierran sus sesiones (como en el inicio de sesión).
  - **Marcar / Quitar Por confirmar** mientras el monto no esté confirmado.
  - **Editar datos del banco** (solo administrador): exige un motivo de 10 a 300 caracteres. El
    monto solo cambia si el movimiento tiene una sola parte y no está confirmado; si tiene
    Additional Reference o sin comprobante, pide además tu contraseña y el cierre abierto. La clave con la
    que las cargas reconocen la fila no cambia, así que el archivo del banco no la duplica.
  - **Eliminar / Restaurar** (solo administrador): eliminar pide motivo y es lógico; el
    movimiento solo se ve con el filtro Mostrar eliminados y las cargas diarias lo omiten. Si
    tiene Additional Reference, su cierre debe estar abierto (también para restaurar).
- **Separación**: muestra en vivo el monto original, la suma actual y la diferencia. **Guardar
  separación** se habilita cuando la diferencia es cero. Cada parte tiene **Asignar el resto a
  esta parte**; **Quitar separación** deja una sola parte por el monto completo. Con 2 o más
  partes, cada una exige LoB e Insured. Si quitas una parte con comentarios, elige a qué parte
  moverlos. Un monto confirmado no se puede separar. Si alguna parte tiene Additional Reference
  o sin comprobante, solo el administrador separa, con motivo, contraseña y los cierres
  abiertos; las partes nuevas heredan la referencia y cada parte debe tener una LoB con el
  código de ese cierre.
- **Comentarios**: formulario arriba y lista abajo con autor, fecha y hora. Si el status no es
  Conciliado, la siguiente acción, el owner y la fecha objetivo (de hoy a un año) son
  obligatorios; con Stopped también el stopper y la dependencia. Los comentarios no se editan
  ni se borran; el administrador puede anularlos con motivo y se ven con **Mostrar anulados**.
- **Confirmación**: si todas las partes tienen LoB e Insured, muestra el correo de B14. Escribe
  el nombre del destinatario (opcional) y pulsa **Copiar correo**: se copia con formato (la tabla
  se conserva en Outlook) y en texto plano ordenado (para el Bloc de notas). El texto del correo
  no se guarda. Después de enviarlo, pega el asunto en **Asunto del correo enviado** y pulsa
  **Marcar monto como confirmado**. Todos ven la insignia **Confirmado** con asunto, autor y
  fecha. Reabrir pide un motivo de 10 a 300 caracteres.
- Eliminar y restaurar piden además **tu contraseña**.
- El rol **lectura** ve todo esto, pero sin formularios.

### Exportar a Excel

En Registros, **Exportar a Excel** (analista y administrador) descarga lo que tienes filtrado en
el formato de la hoja CC: 34 columnas, una sola fila de encabezados y los valores calculados.
Máximo 100 000 filas; si hay más, agrega filtros. Los textos que empiezan con `=`, `+`, `-` o `@`
se guardan como texto con una comilla simple al inicio, para que Excel nunca los ejecute.

## Carga diaria

Menú **Cargas > Diaria** (permiso `cargas.diaria`). Sube el archivo acumulado de Tesorería (`.xlsx`,
hoja CC o la primera hoja, con las columnas del banco: Account, TRC Number, Account Number,
Account Type, Account Name, Post Date, Reference, Amount, Description, Type y Text):

1. La vista previa muestra filas leídas, **nuevas**, **omitidas** (ya existían, por coincidencia
   exacta o flexible, incluidas las eliminadas) y **rechazadas** (por ejemplo, fecha inválida o
   futura), con sus avisos. No se guarda nada todavía y caduca a los 30 minutos.
2. Confirma o cancela. Cada fila nueva crea un movimiento con una asignación por el monto completo,
   sin clasificar. Las columnas de trabajo (LoB, Comentarios_, Status, etc.) se ignoran con aviso.
3. Si entre la vista previa y la confirmación otra carga agregó esos movimientos, no se guarda
   nada y se pide subir el archivo otra vez.

Subir el mismo archivo dos veces no duplica nada: la segunda vista previa muestra 0 nuevas.

## Carga histórica

Menú **Cargas > Histórica** (solo administrador, permiso `cargas.historica`):

1. Elige el archivo `.xlsx` (hoja CC o la primera hoja; máximo 25 MB, sin macros) y el modo:
   - **Agregar**: no borra nada y omite lo que ya existe (coincidencia exacta o flexible de B11.2).
   - **Reemplazar**: borra movimientos, asignaciones y comentarios y carga el archivo. Antes guarda
     un respaldo completo en `data/respaldos/AAAAMMDD_HHMMSS.xlsx`; si el respaldo falla, no se
     borra nada. Pide tu contraseña y escribir la palabra `REEMPLAZAR`. La auditoría nunca se borra.
2. Revisa la vista previa: filas leídas y rechazadas, nuevos, omitidos, separaciones, descuadres
   y valores de catálogo desconocidos. No se guarda nada todavía y caduca a los 30 minutos.
3. Confirma o cancela. La casilla **Crear valores nuevos en los catálogos** (apagada por defecto)
   agrega los valores de LoB, referencia adicional o Comentarios_ que no existan; si no la marcas,
   esas filas se importan con ese campo vacío.

**Historial de cargas** muestra todas las cargas y permite descargar en CSV sus rechazos y avisos.
Solo puede confirmarse una carga a la vez (tabla `bloqueos`, 10 minutos).

### Guía anonimizada para pruebas

Las pruebas P02 a P05 y P21 usan `tests/fixtures/guia_anonima.xlsx`, que se genera en tu equipo a
partir de la guía real. Reemplaza asegurados, referencias, descripciones, textos, cuentas, pólizas,
TRC, comentarios, asuntos y nombres de responsables por valores inventados y verifica que no quede
ningún nombre, cuenta ni póliza original. Solo imprime conteos.

PowerShell (Windows):
```powershell
.\.venv\Scripts\python.exe -m scripts.generar_fixtures --archivo ..\GuiaProcesoBancos.xlsx
```

bash (macOS o Linux):
```bash
.venv/bin/python -m scripts.generar_fixtures --archivo ../GuiaProcesoBancos.xlsx
```

Sin `--archivo` busca `referencia/GuiaProcesoBancos.xlsx`. Si el archivo no existe, esas pruebas
aparecen como omitidas.

## Catálogos

Menú Catálogos (solo administrador, permiso `catalogos.editar`). Para cada catálogo puedes
agregar un valor, renombrarlo, activarlo o desactivarlo y cambiar su orden con las flechas. Los
valores no se borran: un valor desactivado deja de ofrecerse en las listas, pero los registros
que ya lo usan lo conservan. Al renombrar se muestra cuántos registros lo usan. No se aceptan
duplicados (sin distinguir mayúsculas).

En LoB, cada línea tiene su **código de cierre** (por ejemplo CPE, LCF EVT o PAT-CONS), que es
el prefijo de sus Additional Reference; varias LoB pueden compartirlo. Se edita con **Editar**
(mayúsculas, hasta 30 caracteres, sin una palabra «B» seguida de número). Additional Reference es
de solo lectura en Catálogos: sus valores nacen en Cierre de bancos o en la carga histórica.

## Separación de cuentas

Pestaña **Separación** del registro. Las partes pueden ser positivas o negativas, distintas de
cero, y su suma debe ser igual al monto original. Las partes nuevas nacen abiertas: sin LoB, con
Prima en «Prima» y sin Additional Reference. Una parte puede quedar conciliada en un cierre y otra abierta: el
administrador asigna la referencia a cada parte y cualquiera puede seguir separando solo las
partes abiertas; las que tienen referencia aparecen fijas con 🔒 para el analista. Quitar o cambiar
una parte con referencia es solo del administrador, con motivo y contraseña.

Si dos partes tienen la misma LoB, Insured, Policy Number y monto, la separación se guarda y el
sistema muestra una advertencia, porque suele ser una captura duplicada.

## Cambios de Prima con aprobación

Quien no tiene el permiso `prima.aprobar` (el analista) puede **pedir** que un registro pase de
Prima a No Prima (o quitar el valor). El cambio no existe hasta que el administrador de bancos lo
aprueba: el registro conserva su valor y el panel muestra «Cambio a … pendiente de aprobación».
Poner «Prima» en un registro vacío sigue siendo directo, porque es la clasificación diaria.

El administrador ve las solicitudes en **Prima por aprobar** (también aparece un aviso en el
Tablero), marca las que quiera y pulsa **Aprobar las marcadas** o **Rechazar las marcadas** (con
nota opcional). Si Prima cambió por otra vía después de pedirse, la solicitud no se aprueba y se
avisa. El administrador cambia Prima directamente desde el registro; eso cancela la solicitud
pendiente de esa parte. Todo queda en Auditoría.

## Cierre de bancos

Menú **Cierre de bancos** (todos los roles lo ven; solo el administrador de bancos ve los
botones). Un cierre es una Additional Reference con la forma `CÓDIGO B<n> MM-AA [SUFIJO]`, por
ejemplo `CPE B89 12-26` o `CPE B90 12-26 EXT - 1`. La genera el sistema.

- **Resumen**: filtros de periodo (por defecto el mes actual), línea, referencia, estado y
  extraordinario; barra con cierres, registros, suma neta, positivos y negativos; tablas **Por
  Additional Reference** y **Por línea de negocio** (con Total del mes) y **Pendientes de
  cierre por línea** (pendientes, suma, identificados en el periodo y antigüedad del más viejo).
  **Exportar el cierre filtrado** (permiso `registros.exportar`) baja un Excel con las hojas
  Resumen y Registros (formato CC).
- **Asignar** (botón en cada línea de Pendientes):
  1. *Definir*: periodo (no posterior al mes actual), línea, número B (propuesto: el máximo de
     esa línea más uno; otro número pide marcar «Confirmo que el número no es el consecutivo»),
     extraordinario con sufijo (EXT, EXT - 1 u otro) y nota. La referencia se muestra en vivo.
     Si ya hay un cierre abierto de esa línea y periodo, puedes **Agregar** a él.
  2. *Candidatos*: los montos de la línea sin referencia ni sin comprobante, identificados en el
     periodo (o todos los pendientes con la casilla). Filtros de Post Date, Account, texto y
     monto, y excluir los que tienen advertencia. **Seleccionar todo lo filtrado** o **Quitar
     selección**, y casillas por fila; el contador muestra seleccionados, suma neta, positivos y
     negativos.
  3. *Confirmar*: resumen con desglose por Account, casilla «Revisé la selección» y tu
     contraseña. Si la selección cambió desde que la revisaste, no se guarda y pide actualizar.
- **Conciliar lista de montos** (botón en Cierre de bancos y en el detalle de un cierre
  abierto): para la lista de montos de distintos meses y años que le mandan al administrador.
  1. Elige la línea y el cierre nuevo (o un cierre abierto de esa línea).
  2. Pega la lista desde Excel: columnas Post Date (dd/mm/aaaa) y Amount; una tercera columna
     ID opcional busca por el ID de Registros (por ejemplo 1532 o 1532.2). Hasta 2000 renglones.
  3. **Buscar** revisa cada renglón en todos los registros (todas las líneas y años) y muestra
     su estado: Encontrado, Encontrado en otra línea o sin LoB, Varias coincidencias, Ya tiene
     Additional Reference (dice cuál), Repetido en la lista, No existe o Renglón inválido.
  4. En cada renglón decides: asignar el registro, **pasarlo a la LoB de la línea del cierre y
     asignarlo** (queda auditado como cambio de LoB) o **No incluir**. Solo los «Encontrado»
     vienen elegidos. Todos los elegidos reciben la misma Additional Reference: la del cierre.
  5. «Revisé la lista» y tu contraseña. **Descargar resultado en Excel** baja el estado de cada
     renglón, para responder a quien mandó la lista (también desde la pantalla de resultado).
- **Detalle del cierre**: encabezado, totales y registros. Abierto: **Agregar montos**,
  **Quitar seleccionados** (motivo y contraseña) y **Cerrar bordero** (contraseña; avisa si
  quedan montos del periodo sin referencia). Cerrado: **Reabrir** (motivo y contraseña).
- Un lote admite hasta `CIERRE_MAX_LOTE` registros (5000) y es todo o nada: si un registro no
  cumple (otra línea, ya tiene referencia, eliminado), no se asigna ninguno y se muestran los
  primeros 20 con su motivo. Dos operaciones de la misma línea no corren a la vez.
- En **Registros**, el bloque «Cierre de bancos» filtra por Additional Reference (varias, con
  búsqueda), periodo y línea de cierre, estado del cierre, extraordinario y Sin cierre; la barra
  de totales suma todo lo filtrado (no solo la página). Columnas opcionales: Referencia asignada
  por y Fecha de asignación.

## Auditoría

Menú Auditoría (solo administrador, permiso `auditoria.ver_global`). Muestra la bitácora global
con fecha y hora en la zona de `APP_TIMEZONE`, usuario, acción, movimiento, antes y después, IP
y navegador. Filtra por usuario, acción, rango de fechas y movimiento, en páginas de 50.
**Exportar CSV** descarga lo filtrado (máximo 100 000 filas, sin fórmulas) y esa exportación
también queda auditada. Analista y lectura reciben 403; ellos ven el historial de cada
movimiento en su panel.

## Pruebas y calidad

PowerShell (Windows):
```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
```

bash (macOS o Linux):
```bash
.venv/bin/python -m pytest
.venv/bin/python -m ruff check .
.venv/bin/python -m ruff format --check .
```

La prueba de rendimiento P25 (100 000 asignaciones) tarda unos segundos. Para omitirla agrega
`-m "not rendimiento"` a pytest. P02 a P05 y la reimportación de P21 aparecen como omitidas hasta
que generes `tests/fixtures/guia_anonima.xlsx`.

### Pruebas en PostgreSQL

La misma suite corre en PostgreSQL con `--db=postgres` (P23). Levanta una base desechable con
Docker (escucha solo en `127.0.0.1:5433`, sin datos reales) y apágala al terminar.

PowerShell (Windows):
```powershell
docker compose -f docker/docker-compose.pruebas.yml up -d --wait
.\.venv\Scripts\python.exe -m pytest --db=postgres
docker compose -f docker/docker-compose.pruebas.yml down
```

bash (macOS o Linux):
```bash
docker compose -f docker/docker-compose.pruebas.yml up -d --wait
.venv/bin/python -m pytest --db=postgres
docker compose -f docker/docker-compose.pruebas.yml down
```

### Cambio 1 (P26 a P40)

Las pruebas del Cambio 1 están en `tests/integration/test_referencia_permisos.py` (P26, P27,
P32, P33), `test_migracion_cierres.py` (P35), `test_cierres_servicio.py` (P28 a P30, P34, P36),
`test_cierres_web.py` (P31, P39), `test_conciliacion.py` (Conciliar lista de montos),
`tests/rendimiento/test_p37.py` (P37) y `test_p38_p40.py`. P38 revisa el SQL real que el flujo
del cierre manda a la base y falla si algún UPDATE lleva una subconsulta; corre en los dos
motores. P40 falla si alguna prueba de aceptación P01 a P39 se queda sin prueba automática; la
regresión de P01 a P25 es la suite completa en SQLite y en PostgreSQL.

Para usar otra base define `PRUEBAS_DATABASE_URL` (la suite borra y crea las tablas en ella: nunca
apuntes a una base con datos). Las pruebas propias de SQLite (P25 y llaves foráneas de SQLite)
se omiten en PostgreSQL.

## Base de datos, semillas y primer administrador

Antes de sembrar catálogos, copia la guía a `referencia/GuiaProcesoBancos.xlsx` dentro de
`CashControl`. Esa carpeta está en `.gitignore` y nunca se sube.

Ejecuta los pasos en este orden. Las semillas se pueden repetir sin duplicar nada.

PowerShell (Windows):
```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m scripts.sembrar_catalogos
.\.venv\Scripts\python.exe -m scripts.crear_admin
```

bash (macOS o Linux):
```bash
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m scripts.sembrar_catalogos
.venv/bin/python -m scripts.crear_admin
```

- `alembic upgrade head` crea las 20 tablas en la base de `DATABASE_URL` (por defecto `data/app.db`).
- `scripts.sembrar_catalogos` crea los 3 roles, los 20 permisos y los siete catálogos, y muestra
  cuántos valores leyó y creó en cada uno. Acepta `--archivo RUTA` para otra ubicación de la guía.
- `scripts.crear_admin` pide usuario, nombre, correo y contraseña (sin eco). La contraseña debe
  tener al menos 12 caracteres, letras y números, ser distinta del usuario y del correo y no estar
  en `seeds/passwords_comunes.txt`.
- Las LoB salen de `seeds/cat_lob.txt` (58 valores). Para desactivar, sin borrar, las LoB que
  ya no estén en esa lista, agrega `--depurar-lob` (solo hace falta una vez).
- Solo roles y permisos: `python -m seeds.roles_permisos`.

Después de traer una versión nueva del código, actualiza la base y los permisos (no borra
datos; las semillas se pueden repetir):

PowerShell (Windows):
```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m seeds.roles_permisos
```

bash (macOS o Linux):
```bash
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m seeds.roles_permisos
```

Para revertir todas las tablas (borra los datos):

PowerShell (Windows):
```powershell
.\.venv\Scripts\python.exe -m alembic downgrade base
```

bash (macOS o Linux):
```bash
.venv/bin/python -m alembic downgrade base
```

## Respaldos

`scripts.respaldar` copia toda la base (SQLite o PostgreSQL) a un archivo SQLite en
`data/respaldos/AAAAMMDD_HHMMSS.db`, verifica los conteos de cada tabla y, con `--excel`, guarda
también la hoja CC completa. Si `RESPALDO_CLAVE` está definida, cada archivo se cifra (queda
como `.cifrado`, permisos 600) y no queda copia sin cifrar. En producción la clave es obligatoria.

PowerShell (Windows):
```powershell
.\.venv\Scripts\python.exe -m scripts.respaldar --generar-clave
.\.venv\Scripts\python.exe -m scripts.respaldar --excel
.\.venv\Scripts\python.exe -m scripts.respaldar --descifrar data\respaldos\20261215_120000.db.cifrado
```

bash (macOS o Linux):
```bash
.venv/bin/python -m scripts.respaldar --generar-clave
.venv/bin/python -m scripts.respaldar --excel
.venv/bin/python -m scripts.respaldar --descifrar data/respaldos/20261215_120000.db.cifrado
```

Guarda `RESPALDO_CLAVE` fuera del servidor (por ejemplo en un gestor de contraseñas): sin ella
no se puede descifrar ningún respaldo.

## Copiar la base a otro servidor

`scripts.copiar_bd` copia todos los datos entre dos `DATABASE_URL` en orden de dependencias y
verifica los conteos (por ejemplo, de tu SQLite local al PostgreSQL de producción). El destino
debe tener las tablas creadas (`alembic upgrade head`) y estar vacío. Pasa las cadenas por
variables de entorno para que no queden en el historial de la terminal.

PowerShell (Windows):
```powershell
$env:COPIA_ORIGEN = "sqlite:///./data/app.db"
$env:COPIA_DESTINO = Read-Host "Cadena de conexión destino"
.\.venv\Scripts\python.exe -m scripts.copiar_bd
Remove-Item Env:COPIA_ORIGEN, Env:COPIA_DESTINO
```

bash (macOS o Linux):
```bash
export COPIA_ORIGEN="sqlite:///./data/app.db"
read -rs -p "Cadena de conexión destino: " COPIA_DESTINO && export COPIA_DESTINO
.venv/bin/python -m scripts.copiar_bd
unset COPIA_ORIGEN COPIA_DESTINO
```

## Despliegue con Docker

`docker/docker-compose.yml` levanta cuatro servicios:

- `db`: PostgreSQL 18, sin puertos publicados. El dueño de la base (`POSTGRES_USER`) solo lo usan
  las migraciones; la aplicación entra con `APP_DB_USER`, que solo lee y escribe datos (sin DDL).
- `migrar`: corre `alembic upgrade head` con el usuario dueño y termina.
- `app`: la aplicación (usuario `cash` sin privilegios, sistema de archivos de solo lectura salvo
  `/app/data`). Arranca solo si la migración terminó bien.
- `caddy`: único servicio expuesto (puertos 80 y 443). Da HTTPS y redirige HTTP a HTTPS.

Requisitos: Docker Desktop (Windows o macOS) o Docker Engine con el plugin compose (Linux).

### 1. Crear docker/.env

Copia el ejemplo y llena cada valor. `docker/.env` está en `.gitignore`: nunca lo subas.

PowerShell (Windows):
```powershell
Copy-Item docker\.env.example docker\.env
python -c "import secrets; print(secrets.token_urlsafe(48))"
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
notepad docker\.env
```

bash (macOS o Linux):
```bash
cp docker/.env.example docker/.env
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
chmod 600 docker/.env && nano docker/.env
```

Usa el primer comando una vez para cada uno de `SECRET_KEY`, `POSTGRES_PASSWORD` y
`APP_DB_PASSWORD` (generan solo letras, números, `-` y `_`, seguros dentro de una cadena de
conexión), y el segundo para `RESPALDO_CLAVE`. Para probar en tu equipo deja `DOMINIO=localhost`.

### 2. Construir y levantar

PowerShell (Windows):
```powershell
docker compose -f docker/docker-compose.yml --env-file docker/.env up -d --build
docker compose -f docker/docker-compose.yml --env-file docker/.env ps -a
```

bash (macOS o Linux):
```bash
docker compose -f docker/docker-compose.yml --env-file docker/.env up -d --build
docker compose -f docker/docker-compose.yml --env-file docker/.env ps -a
```

Debes ver `db` y `app` como `healthy`, `caddy` como `Up` y `migrar` como `Exited (0)`.

### 3. Sembrar catálogos y crear el administrador

La guía se monta solo para esta orden y en modo lectura; no queda dentro de la imagen.

PowerShell (Windows):
```powershell
docker compose -f docker/docker-compose.yml --env-file docker/.env run --rm -v "${PWD}\referencia:/app/referencia:ro" app python -m scripts.sembrar_catalogos
docker compose -f docker/docker-compose.yml --env-file docker/.env run --rm app python -m scripts.crear_admin
```

bash (macOS o Linux):
```bash
docker compose -f docker/docker-compose.yml --env-file docker/.env run --rm -v "$PWD/referencia:/app/referencia:ro" app python -m scripts.sembrar_catalogos
docker compose -f docker/docker-compose.yml --env-file docker/.env run --rm app python -m scripts.crear_admin
```

Para empezar con los datos de tu SQLite local en lugar de una base vacía, copia antes de crear
el administrador (la base debe estar recién migrada y vacía, así que no siembres). La copia
corre en un contenedor de la misma red, con el usuario dueño de la base y tu `data/` montada en
solo lectura. Escribe la contraseña de `POSTGRES_PASSWORD` cuando la pida:

PowerShell (Windows):
```powershell
$clave = Read-Host "POSTGRES_PASSWORD"
$env:COPIA_ORIGEN = "sqlite:////origen/app.db"
$env:COPIA_DESTINO = "postgresql+psycopg://cash_migraciones:$clave@db:5432/cash"
docker compose -f docker/docker-compose.yml --env-file docker/.env run --rm -v "${PWD}\data:/origen:ro" -e COPIA_ORIGEN -e COPIA_DESTINO app python -m scripts.copiar_bd
Remove-Item Env:COPIA_ORIGEN, Env:COPIA_DESTINO; Remove-Variable clave
```

bash (macOS o Linux):
```bash
read -rs -p "POSTGRES_PASSWORD: " clave; echo
export COPIA_ORIGEN="sqlite:////origen/app.db"
export COPIA_DESTINO="postgresql+psycopg://cash_migraciones:$clave@db:5432/cash"
docker compose -f docker/docker-compose.yml --env-file docker/.env run --rm -v "$PWD/data:/origen:ro" -e COPIA_ORIGEN -e COPIA_DESTINO app python -m scripts.copiar_bd
unset COPIA_ORIGEN COPIA_DESTINO clave
```

Los usuarios copiados conservan sus contraseñas; `scripts.crear_admin` solo hace falta si
quieres otro administrador.

### 4. Entrar

Abre https://localhost. Con `DOMINIO=localhost`, Caddy usa su propia autoridad local y el
navegador avisará que el certificado no es de confianza. Para confiar en ella, copia el
certificado raíz y agrégalo al almacén del sistema:

PowerShell (Windows, como administrador):
```powershell
docker compose -f docker/docker-compose.yml --env-file docker/.env cp caddy:/data/caddy/pki/authorities/local/root.crt caddy-local.crt
Import-Certificate -FilePath caddy-local.crt -CertStoreLocation Cert:\LocalMachine\Root
```

bash (macOS):
```bash
docker compose -f docker/docker-compose.yml --env-file docker/.env cp caddy:/data/caddy/pki/authorities/local/root.crt caddy-local.crt
sudo security add-trusted-cert -d -r trustRoot -k /Library/Keychains/System.keychain caddy-local.crt
```

En un servidor con nombre público, pon ese nombre en `DOMINIO` y abre los puertos 80 y 443:
Caddy obtiene y renueva el certificado solo.

### 5. Respaldos en Docker

Los respaldos quedan cifrados en el volumen de la aplicación. Cópialos fuera del servidor:

PowerShell (Windows):
```powershell
docker compose -f docker/docker-compose.yml --env-file docker/.env run --rm app python -m scripts.respaldar --excel
docker compose -f docker/docker-compose.yml --env-file docker/.env cp app:/app/data/respaldos .\respaldos
```

bash (macOS o Linux):
```bash
docker compose -f docker/docker-compose.yml --env-file docker/.env run --rm app python -m scripts.respaldar --excel
docker compose -f docker/docker-compose.yml --env-file docker/.env cp app:/app/data/respaldos ./respaldos
```

### 6. Actualizar o detener

Después de traer cambios del repositorio, `up -d --build` reconstruye la imagen y corre las
migraciones nuevas antes de arrancar la aplicación. `down` detiene todo y conserva los datos;
`down -v` **borra** los volúmenes (base, respaldos y certificados).

PowerShell (Windows):
```powershell
docker compose -f docker/docker-compose.yml --env-file docker/.env up -d --build
docker compose -f docker/docker-compose.yml --env-file docker/.env down
```

bash (macOS o Linux):
```bash
docker compose -f docker/docker-compose.yml --env-file docker/.env up -d --build
docker compose -f docker/docker-compose.yml --env-file docker/.env down
```

### Demostración en Render y Neon

`render.yaml` publica una demostración gratuita, solo con datos inventados, para enseñar el
sistema. Pasos en `docs/DEMO_NUBE.md`. No es un despliegue de producción.

### Base de datos externa

Si la base no está en este compose (un PostgreSQL administrado), crea igual dos usuarios
(dueño para migraciones y usuario de aplicación solo con SELECT, INSERT, UPDATE y DELETE; ver
`docker/postgres/01_usuario_app.sh`) y exige TLS agregando `?sslmode=verify-full` a ambas
cadenas de conexión (B10.17).

## Actualizar requirements.lock

Después de cambiar `requirements.txt`:

PowerShell (Windows):
```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip freeze | Out-File -Encoding ascii requirements.lock
```

bash (macOS o Linux):
```bash
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip freeze > requirements.lock
```

## Datos sensibles

La carpeta `referencia/` (con `GuiaProcesoBancos.xlsx`) va dentro de `CashControl` y está en
`.gitignore`. Nunca se sube a git. Las pruebas usan solo datos anonimizados de `tests/fixtures`.

## Documentación

- `docs/DECISIONES.md`: decisiones tomadas y su motivo.
- `docs/SEGURIDAD.md`: las 18 reglas de seguridad de B10 con su evidencia.
- `docs/DEMO_NUBE.md`: publicar la demostración en Render y Neon.
- `CHANGELOG.md`: cambios por fase.
- `app/static/vendor/VERSIONES.md`: origen y hash de HTMX y Pico.css.
