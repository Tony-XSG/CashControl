# Demostración en la nube (Render + Neon)

Publica CashControl en una dirección HTTPS fija y gratuita para que TI y dirección lo prueben.
**Solo lleva datos inventados** y todas las páginas lo avisan. No es el despliegue de
producción: ese es `docker/docker-compose.yml`.

- **Render** ejecuta la aplicación con la misma imagen de `docker/Dockerfile`. La configuración
  está en `render.yaml`.
- **Neon** guarda la base PostgreSQL.
- Al arrancar, `scripts/iniciar_demo.py` aplica las migraciones y, si la base está vacía, crea
  1500 registros, catálogos, cierres y tres usuarios inventados (`scripts/preparar_demo.py`).

## 1. Subir la rama a GitHub

PowerShell (Windows) y bash (macOS o Linux):

```
git push -u origin demo-nube
```

## 2. Crear la base en Neon

1. Entra a <https://console.neon.tech> y crea una cuenta.
2. Crea un proyecto llamado `cashcontrol-demo`, en AWS, región **US East (N. Virginia)**.
3. Pulsa **Connect** y copia la cadena de conexión completa (empieza con `postgresql://`).

La cadena lleva la contraseña de la base: pégala solo en Render, no en correos, chats ni git.

## 3. Publicar en Render

1. Entra a <https://dashboard.render.com> y crea una cuenta.
2. Pulsa **New > Blueprint**, conecta GitHub y elige el repositorio. Autoriza solo ese.
3. Elige la rama `demo-nube`. Render lee `render.yaml`.
4. Escribe los dos valores que pide:
   - `DATABASE_URL`: la cadena de Neon, tal como la copiaste.
   - `DEMO_PASSWORD`: una contraseña nueva para los usuarios de la demostración, con al menos
     12 caracteres, letras y números. No uses una que ya tengas en otro sitio.
5. Pulsa **Deploy Blueprint**. El primer arranque tarda varios minutos: construye la imagen y
   crea los datos.
6. Abre la dirección `https://….onrender.com` que muestra el servicio.

## 4. Entrar

Los tres usan la contraseña de `DEMO_PASSWORD`:

| Usuario | Rol | Qué enseñar |
|---|---|---|
| `demo.admin` | Administrador de bancos | Todo: cierres, cargas, usuarios y auditoría |
| `demo.analista` | Analista | Clasificar, separar, comentar y pedir cambios de Prima |
| `demo.lectura` | Lectura | Consulta sin poder modificar |

## Antes de una reunión

- Abre la dirección unos minutos antes. Tras 15 minutos sin uso el servicio se duerme y tarda
  cerca de un minuto en despertar.
- Si todos entran desde la misma red, el límite de 10 inicios de sesión por minuto se comparte.
- Cinco contraseñas incorrectas bloquean a ese usuario 15 minutos.

## Volver a empezar con datos nuevos

Los cambios hechos durante una demostración se conservan. Para borrarlos y crear todo de nuevo
(también si alguien cambió una contraseña), abre **SQL Editor** en el proyecto
`cashcontrol-demo` de Neon y ejecuta:

```sql
DROP SCHEMA public CASCADE;
CREATE SCHEMA public;
```

Después, en Render, pulsa **Manual Deploy**. Comprueba antes que estás en el proyecto de la
demostración: esto borra toda la base.

## Si no arranca

Revisa **Logs** en Render.

| Mensaje | Qué hacer |
|---|---|
| `Falta DATABASE_URL` o `Falta DEMO_PASSWORD` | Agrégala en **Environment** |
| `DEMO_PASSWORD no cumple la política` | Usa 12 caracteres o más, con letras y números |
| `password authentication failed` | Copia otra vez la cadena de Neon en `DATABASE_URL` |

## Diferencias con producción

- Un solo usuario de base de datos hace las migraciones y atiende la aplicación. En producción
  son dos (B10.17).
- Los tres usuarios comparten contraseña.
- No hay respaldos: los datos se pueden volver a generar.
- El código se sube a Render para construir la imagen. Los movimientos reales, `.env` y
  `referencia/` están fuera de git y no se envían.

## Terminar

Borra el servicio en Render y el proyecto en Neon.
