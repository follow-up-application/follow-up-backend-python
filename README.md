# FollowUp - Servicio de Reportes y Certificados (Python + Django)

Microservicio especializado en la generación asíncrona de reportes PDF/XLSX y certificados oficiales con validación pública, perteneciente al Trabajo Final Integrador de Programación IV.

## Arquitectura

- **Node.js (`follow-up-backend-node`):** API pública que atiende al frontend, valida el JWT del usuario, aplica autorización por rol e idempotencia y reenvía las solicitudes de documentos a este servicio.
- **Django (este repositorio):** API interna de reportes. Lee datos académicos de PostgreSQL en modo lectura y genera documentos en segundo plano con Celery.
- **PostgreSQL:** Node escribe en el schema `public`; Django escribe sus jobs y certificados en el schema `reportes` y lee las tablas académicas de `public`.
- **Redis:** broker y backend de resultados de Celery.
- **Integración:** Node llama a Django con el header `X-Service-Token`. Ese token no es un JWT de usuario y nunca se expone al cliente.

## Requisitos

- Python 3.12 o superior.
- PostgreSQL 16.
- Redis 7 o superior.
- Un worker de Celery en ejecución para procesar los documentos.
- Opcional: Docker para levantar PostgreSQL y Redis.

## Puesta en marcha

### 1. Base de datos

Se recomienda reutilizar la PostgreSQL del repositorio Node. Desde `follow-up-backend-node`:

```bash
docker compose up -d db
```

Ese compose publica PostgreSQL en `localhost:55432` y crea el usuario/base `follow`. Si usás otra instalación, ajustá los puertos y credenciales en `.env`.

### 2. Roles y schema

Django necesita dos conexiones a la misma base:

- `DATABASE_URL`: lectura de las tablas académicas de `public`.
- `JOBS_DATABASE_URL`: lectura/escritura de `DocumentJob` y `Certificate` en `reportes`.

El `.env.example` usa los roles `reports_reader` y `reports_writer`. Si copiás ese archivo, creá los roles antes de migrar. Conectado como un usuario administrador de PostgreSQL:

```sql
CREATE ROLE reports_reader LOGIN PASSWORD 'reports_reader';
CREATE ROLE reports_writer LOGIN PASSWORD 'reports_writer';

GRANT CONNECT ON DATABASE follow TO reports_reader, reports_writer;

GRANT USAGE ON SCHEMA public TO reports_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO reports_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO reports_reader;

CREATE SCHEMA IF NOT EXISTS reportes AUTHORIZATION reports_writer;
GRANT USAGE, CREATE ON SCHEMA reportes TO reports_writer;
```

Si preferís una configuración local rápida usando el usuario `follow` del compose de Node, configurá ambas URLs con ese usuario y creá el schema así:

```sql
CREATE SCHEMA IF NOT EXISTS reportes AUTHORIZATION follow;
GRANT USAGE, CREATE ON SCHEMA reportes TO follow;
```

No ejecutes las migraciones de Django con `--database=follow`: las tablas de `reports` viven en la conexión `default`, con `search_path=reportes`.

### 3. Entorno virtual

Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Linux/macOS:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Variables de entorno

Copiar el ejemplo y ajustar los valores:

```powershell
Copy-Item .env.example .env
```

```bash
cp .env.example .env
```

| Variable | Uso |
| --- | --- |
| `DJANGO_SECRET_KEY` | Clave local de Django. |
| `DEBUG` | `True` en desarrollo. |
| `ALLOWED_HOSTS` | Debe incluir `localhost`, `127.0.0.1` y el host usado por Docker (`reports`). |
| `DATABASE_URL` | Conexión de lectura a la base académica compartida (`public`). |
| `JOBS_DATABASE_URL` | Conexión de escritura al schema `reportes`. |
| `REDIS_URL` | URL de Redis para Celery. Por defecto `redis://localhost:6379/0`. |
| `SERVICE_TOKEN` | Token interno compartido con Node. Debe ser idéntico a `REPORTS_SERVICE_TOKEN` de Node. |
| `STORAGE_DIR` | Directorio donde se guardan los PDF/XLSX generados. |
| `DOCUMENT_TTL_HOURS` | Vigencia de los documentos generados. |
| `MAX_ROWS` | Límite de filas por reporte. |
| `TIME_ZONE` | Zona horaria usada por Django y Celery. |

Si usás PostgreSQL del compose de Node, cambiá el puerto `5432` de `.env.example` por `55432`.

Ejemplo de configuración local usando el usuario `follow`:

```dotenv
DATABASE_URL=postgres://follow:follow@localhost:55432/follow
JOBS_DATABASE_URL=postgres://follow:follow@localhost:55432/follow
REDIS_URL=redis://localhost:6379/0
SERVICE_TOKEN=followup-secret-service-token-2026
```

### 5. Migraciones

```bash
python manage.py migrate
```

La migración `reports.0002_documentjob_kind` agrega la distinción entre `reporte` y `certificado`, necesaria porque algunos tipos (`asistencia`, `calificaciones`) existen en ambos catálogos.

Verificar que no falten migraciones:

```bash
python manage.py makemigrations --check --dry-run
```

### 6. Redis

Si no está corriendo:

```bash
docker run -d --name follow-up-reports-redis -p 6379:6379 redis:7-alpine
```

Verificar:

```bash
docker ps --filter name=follow-up-reports-redis
```

### 7. Servidor Django

```bash
python manage.py runserver 8000
```

Verificar:

```bash
curl.exe http://localhost:8000/health
curl.exe http://localhost:8000/ready
```

`/health` solo comprueba el proceso; `/ready` comprueba las conexiones `default` y `follow`.

### 8. Worker Celery

Sin el worker, los jobs quedan en estado `pendiente`. En Windows usar `--pool=solo`:

```powershell
celery -A config worker --pool=solo -l info
```

En Linux/macOS:

```bash
celery -A config worker -l info
```

Para desarrollo, mantener Django, Redis y el worker Celery activos en terminales separadas.

## Conexión con Node

Node debe apuntar a este servicio con estas variables:

| Variable Node | Valor local | Uso |
| --- | --- | --- |
| `REPORTS_API_URL` | `http://localhost:8000/api/v1` | URL interna de Django. |
| `REPORTS_SERVICE_TOKEN` | Igual a `SERVICE_TOKEN` de Django | Se envía como `X-Service-Token`. |
| `REPORTS_TIMEOUT_MS` | `10000` | Timeout de las llamadas internas. |

Node corre por defecto en `http://localhost:3000/api/v1`. El flujo es:

1. El cliente inicia sesión contra Node y obtiene un JWT.
2. Node valida el JWT, el rol y la `Idempotency-Key`.
3. Node llama a Django con `X-Service-Token` y el `Idempotency-Key`.
4. Django crea el job en `reportes` y responde `202`.
5. Celery genera el archivo y actualiza el job.
6. Node consulta o descarga el documento y lo devuelve al cliente.

Para verificar la conexión completa:

```powershell
# 1. Catálogo a través de Node (requiere login y JWT)
curl.exe http://localhost:3000/api/v1/documentos/tipos -H "Authorization: Bearer <jwt>"

# 2. Crear un reporte a través de Node
curl.exe -X POST http://localhost:3000/api/v1/reportes/inscripciones `
  -H "Authorization: Bearer <jwt>" `
  -H "Idempotency-Key: prueba-reporte-001" `
  -H "Content-Type: application/json" `
  -d '{"formato":"pdf","cicloLectivoId":"22222222-2222-4222-8222-222222222222"}'
```

El segundo request devuelve un job; consultar `GET /api/v1/documentos/:id` hasta que `estado` sea `listo` y luego descargar con `GET /api/v1/documentos/:id/descargar`.

## Endpoints de Django

Todas las rutas de creación y consulta requieren `X-Service-Token`, excepto las públicas indicadas.

| Método | Ruta | Descripción |
| --- | --- | --- |
| `GET` | `/health` | Healthcheck del proceso. Público. |
| `GET` | `/ready` | Readiness de ambas conexiones PostgreSQL. Público. |
| `GET` | `/api/v1/documentos/tipos` | Catálogo de reportes y certificados. |
| `POST` | `/api/v1/reportes/:tipo` | Crea un job de reporte. |
| `POST` | `/api/v1/certificados/:tipo` | Crea un job de certificado. |
| `GET` | `/api/v1/documentos/:id` | Estado del job. |
| `GET` | `/api/v1/documentos/:id/descargar` | Descarga el PDF/XLSX generado. |
| `POST` | `/api/v1/documentos/:id/cancelar` | Cancela un job pendiente. |
| `GET` | `/api/v1/certificados/verificar?numero=&hash=` | Verificación pública del certificado. |
| `POST` | `/api/v1/certificados/:id/anular` | Anula un certificado. |

Tipos de reporte: `asistencia`, `calificaciones`, `condiciones`, `inscripciones`, `auditoria`.

Tipos de certificado: `regularidad`, `calificaciones`, `asistencia`, `inscripcion`.

## Tests y verificación

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test reports
```

El test runner configura el schema `public` únicamente en la base de test, porque una base nueva no tiene el schema `reportes`. En ejecución normal Django sigue usando `reportes`.

Tests cubiertos:

- valor por defecto de `DocumentJob.kind`;
- reportes con tipos que también existen como certificados;
- emisión de certificados;
- guardado correcto de `kind` desde las rutas de reportes y certificados.

## Problemas frecuentes

- **`ModuleNotFoundError: No module named 'packaging'`:** ejecutar `pip install -r requirements.txt` dentro del entorno virtual.
- **`no schema has been selected to create in`:** crear el schema `reportes` y otorgar permisos antes de migrar, o ejecutar los tests con el test runner incluido.
- **Job siempre en `pendiente`:** Redis o el worker Celery no están corriendo.
- **Django responde 401/403:** `SERVICE_TOKEN` de Django no coincide con `REPORTS_SERVICE_TOKEN` de Node.
- **Error de UUID `None` al procesar un reporte:** aplicar `python manage.py migrate`; la corrección de `kind` está en la migración `0002`.
- **Node no llega a Django:** verificar que `REPORTS_API_URL` apunte a `http://localhost:8000/api/v1` y que Django esté escuchando en `8000`.

## Colección Postman

La colección de Reports está en `reports/documents/postman/`:

- `follow-reports.postman_collection.json`
- `follow-reports.postman_environment.json` (contiene secretos locales; no versionar).

La colección permite probar Django directamente. Para probar el flujo integrado, usar la colección de Node y el login normal de usuarios.

## Roadmap

- [x] Entorno virtual, dependencias y proyecto Django.
- [x] PostgreSQL con router de lectura/escritura por schema.
- [x] Modelos `DocumentJob` y `Certificate`.
- [x] Middleware de `X-Service-Token` e idempotencia.
- [x] Generación de PDF y XLSX.
- [x] Consultas de solo lectura y catálogo de tipos.
- [x] Celery con Redis.
- [x] Endpoints REST v1.
- [x] Distinción explícita entre reportes y certificados.
- [x] Generación automática de OpenAPI y actualización de colecciones.
