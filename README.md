# Control de Asistencia — E.B. Humberto Tejera

Aplicación web desarrollada en **Python 3.13+** y **Django 6.0+** para el registro, control y gestión integral de la asistencia del personal de la **Escuela Bolivariana "Humberto Tejera" (Mérida)**, adscrita al **Ministerio del Poder Popular para la Educación (MPPE)**.

---

## Características Principales

### 1. Reloj Público de Marcación (`/`)
- Reloj y fecha digital sincronizados con la zona horaria oficial `America/Caracas`.
- Consulta AJAX en vivo por cédula de identidad (`/search-user/<identity_card>/`) que muestra nombre completo, cédula y cargo institucional antes de registrar la marcación.
- **Marcación Dual Continua**: soporta entrada (`CI`), salida (`CO`) y múltiples bloques de re-entrada en la misma jornada.
- Cierre automático (`NCO`) de marcas incompletas de días anteriores o al superar `SystemConfig.max_checkout_time`.

### 2. Seguridad Administrativa y Suspensión por Inactividad
- Acceso exclusivo para usuarios con rol `admin` mediante correo electrónico y contraseña (`/login/`).
- Pantalla de suspensión automática por inactividad sincronizada entre pestañas (`localStorage`) según `idle_timeout_minutes` (1 a 60 minutos), con desbloqueo mediante verificación AJAX de contraseña (`/admin-panel/verify-password/`).

### 3. Gestión Integral de Personal y Organigrama MPPE
- Roles de acceso (`admin` / `worker`) y bandera `registers_attendance` para controlar si el personal directivo/administrativo registra marcación diaria.
- Cargos institucionales basados en el organigrama oficial del MPPE ("Planteles de la Nueva Generación") y personal obrero.
- Búsqueda y filtrado por cargo, nombre, cédula o correo.
- Retiro lógico (*Soft Delete*) y restauración de personal sin pérdida del historial.

### 4. Matriz de Asistencias, Histórico Mensual, Auditoría y Exportación
- Matriz semanal (últimos 7 días) con paginación dinámica (`10`, `50`, `100`), detalle completo para jornadas con más de 3 bloques y modal de métricas individuales por rango temporal.
- Edición, creación y eliminación manual de bloques con validaciones estrictas de consistencia horaria y registro obligatorio en `AttendanceChangeLog` (`/admin-panel/changelogs/`).
- Calendario histórico mensual navegable por mes y año.
- Exportación global e individual en **PDF**, **XLSX**, **ODS** y **CSV (UTF-8 con BOM)**.

---

## Estructura del Proyecto

```text
HumbertoTejera/
├── attendance/
│   ├── management/commands/
│   │   ├── bootstrap_initial.py
│   │   └── create_admin.py
│   ├── migrations/
│   ├── static/attendance/icons/
│   │   └── escudo_ht.svg
│   ├── templates/attendance/
│   ├── admin.py
│   ├── context_processors.py
│   ├── forms.py
│   ├── models.py
│   ├── tests.py
│   ├── urls.py
│   └── views.py
├── attendanceHT/
│   ├── health.py
│   ├── settings.py
│   ├── urls.py
│   └── wsgi.py
├── docker/
│   ├── entrypoint.sh
│   └── nginx.conf
├── compose.yaml
├── create_admin.py
├── Dockerfile
├── INSTALACION_DOCKER.md
├── manage.py
├── requirements.txt
└── seed.py
```

---

## Despliegue Rápido con Docker

```bash
cp .env.example .env
docker compose up -d --build
```

Consulte la guía completa de despliegue, variables de entorno y mantenimiento en [INSTALACION_DOCKER.md](INSTALACION_DOCKER.md).

---

## Desarrollo Local (SQLite3)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py bootstrap_initial
python seed.py          # Opcional: datos de ejemplo
python manage.py runserver
```

## Comandos de Administración

```bash
# Creación interactiva de administrador
python manage.py create_admin

# Creación no interactiva
python manage.py create_admin \
  --email "subdirector@ebhumbertotejera.edu.ve" \
  --ci "12345678" \
  --full_name "Subdirección Académica" \
  --position "Subdirector(a) Académico(a)" \
  --password "ClaveSegura2026!" \
  --no-input
```
