# Instalación con Docker — Control de Asistencia E.B. "Humberto Tejera"

Despliegue "zero-touch" con **PostgreSQL 17.6**, **Django 6.0 + Gunicorn (3 workers)** y **Nginx unprivileged**, con red interna `backend` aislada y contenedores de aplicación en modo `read_only: true` y `cap_drop: ALL`.

## 1. Requisitos previos

- **Docker Engine** 24 o superior.
- **Docker Compose v2** (`docker compose`).

```bash
docker --version && docker compose version
```

## 2. Puesta en marcha

```bash
cp .env.example .env
docker compose up -d --build
```

Compruebe que todos los servicios alcancen el estado `healthy`:

```bash
docker compose ps
```

Acceda desde el navegador a <http://localhost:8000/>.

### Inicialización automática (`docker/entrypoint.sh`)

En cada arranque del servicio `web`:
1. Genera `DJANGO_SECRET_KEY` si no fue definida y la persiste en el volumen `app_data`.
2. Espera activamente a PostgreSQL.
3. Ejecuta `python manage.py migrate --noinput`.
4. Recopila archivos estáticos con `collectstatic` para Nginx.
5. Ejecuta `python manage.py bootstrap_initial` (crea `SystemConfig` y el primer administrador si aún no existen).
6. Si `SEED_DEMO_DATA=true`, ejecuta `python seed.py` una única vez (marca `.demo_seeded` en `/data`).

## 3. Servicios y credenciales por defecto (entorno local)

| Servicio | Imagen | Puerto host | Red | Notas |
|---|---|---|---|---|
| `nginx` | `nginxinc/nginx-unprivileged:1.28.0-alpine` | `8000` → `8080` | `frontend` | Único punto de entrada público; sirve `/static/` |
| `web` | Build multi-etapa (`python:3.13.7-slim-bookworm`) | *ninguno* | `frontend` + `backend` | Gunicorn (3 workers), usuario UID `10001`, `read_only` |
| `db` | `postgres:17.6-alpine3.22` | *ninguno* | `backend` (interna) | No expuesta al host |

| Acceso | Valor por defecto (`.env.example`) |
|---|---|
| URL principal | <http://localhost:8000/> |
| Administrador inicial | `direccion@ebhumbertotejera.edu.ve` |
| Contraseña inicial | `Admin-HT-2026!` (si `ADMIN_PASSWORD` se deja vacía, se autogenera y se imprime en `docker compose logs web`) |
| Base de datos PostgreSQL | BD `attendance_ht`, usuario `attendance_ht` |

> [!WARNING]
> En producción cambie `POSTGRES_PASSWORD`, `ADMIN_PASSWORD`, defina `DJANGO_SECRET_KEY`, ajuste `DJANGO_ALLOWED_HOSTS` y `DJANGO_CSRF_TRUSTED_ORIGINS`, y coloque terminación TLS/HTTPS delante de Nginx.

## 4. Comandos útiles de mantenimiento

```bash
docker compose ps
docker compose logs -f web
docker compose exec web python manage.py test
docker compose exec web python manage.py create_admin
docker compose exec -T db pg_dump -U attendance_ht attendance_ht > backup_ht.sql
docker compose exec -T db psql -U attendance_ht attendance_ht < backup_ht.sql
docker compose down
```
