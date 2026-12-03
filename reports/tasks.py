import hashlib
import json
import logging
from pathlib import Path
from celery import shared_task
from django.conf import settings
from django.utils import timezone

from reports.documents.pdf import build_pdf
from reports.documents.storage import job_path, sha256_file
from reports.documents.xlsx import build_xlsx
from reports.models import Certificate, DocumentJob
from reports.queries.base import execute_query
from reports.registry import CERTIFICADOS, REPORTES

logger = logging.getLogger(__name__)


def obtener_datos_institucion() -> dict:
    """
    Lee los datos institucionales (nombre, cue, direccion, telefono, email)
    desde la tabla instituciones en la BD academica, con fallback seguro.
    """
    fallback = {"nombre": getattr(settings, "INSTITUCION_NOMBRE", "Institucion Educativa")}
    try:
        sql = "SELECT nombre, cue, direccion, telefono, email FROM instituciones LIMIT 1;"
        _, filas = execute_query(sql)
        if not filas:
            return fallback
        nombre, cue, direccion, telefono, email = filas[0]
        return {
            "nombre": nombre or fallback["nombre"],
            "cue": cue or "",
            "direccion": direccion or "",
            "telefono": telefono or "",
            "email": email or "",
        }
    except Exception as err:
        logger.debug(f"No se pudieron leer datos de instituciones (usando fallback): {err}")
        return fallback


def obtener_nombre_alumno(alumno_id: str | None) -> str:
    """
    Obtiene el nombre completo del alumno para el parrafo formal de certificados,
    con fallback silencioso si no existe o falla la consulta.
    """
    if not alumno_id or alumno_id == "None":
        return ""
    try:
        sql = "SELECT first_name || ' ' || last_name FROM users WHERE id = %(alumno_id)s::uuid LIMIT 1;"
        _, filas = execute_query(sql, {"alumno_id": alumno_id})
        if filas and filas[0][0]:
            return str(filas[0][0]).strip()
    except Exception as err:
        logger.debug(f"No se pudo leer nombre de alumno {alumno_id}: {err}")
    return ""


def preparar_datos_certificado(job: DocumentJob) -> dict:
    """
    Calcula el numero secuencial oficial, el payload y el hash SHA-256 canonico
    antes de renderizar el PDF para poder incrustarlos en el codigo QR.
    """
    current_year = timezone.now().year
    prefix = f"CERT-{current_year}-"

    ultimo_cert = (
        Certificate.objects.filter(numero__startswith=prefix)
        .order_by("-numero")
        .first()
    )
    if ultimo_cert:
        try:
            ultimo_num = int(ultimo_cert.numero.split("-")[-1])
            siguiente_num = ultimo_num + 1
        except (ValueError, IndexError):
            siguiente_num = 1
    else:
        siguiente_num = 1

    numero = f"{prefix}{siguiente_num:06d}"

    payload = {
        "numero": numero,
        "tipo": job.tipo,
        "alumno_id": str(job.filtros.get("alumnoId") or job.filtros.get("alumno_id")),
        "ciclo_lectivo_id": str(job.filtros.get("cicloLectivoId") or job.filtros.get("ciclo_id")),
        "solicitado_por": str(job.solicitado_por),
        "emitido_en": timezone.now().isoformat(),
    }
    canonical_payload = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    hash_sha256 = hashlib.sha256(canonical_payload.encode("utf-8")).hexdigest()

    return {
        "numero": numero,
        "payload": payload,
        "hash_sha256": hash_sha256,
    }


def emitir_certificado(job: DocumentJob, cert_data: dict | None = None) -> Certificate:
    """
    Persiste el certificado oficial en la base de datos usando los datos canonicos
    ya incrustados en el QR del PDF (o generandolos si se invoca directamente).
    """
    if cert_data is None:
        cert_data = preparar_datos_certificado(job)

    payload = cert_data["payload"]
    certificado = Certificate.objects.create(
        numero=cert_data["numero"],
        tipo=job.tipo,
        alumno_id=payload["alumno_id"],
        ciclo_lectivo_id=payload["ciclo_lectivo_id"],
        job=job,
        payload=payload,
        hash_sha256=cert_data["hash_sha256"],
        pdf_path=job.storage_path,
    )
    return certificado


@shared_task(bind=True, max_retries=3)
def generar_documento(self, job_id: str) -> None:
    """
    Tarea asincrona de Celery que procesa la generacion de un reporte o certificado.
    """
    try:
        job = DocumentJob.objects.get(id=job_id)
    except DocumentJob.DoesNotExist:
        logger.error(f"Job no encontrado: {job_id}")
        return

    job.estado = "procesando"
    job.progreso = 10
    job.save(update_fields=["estado", "progreso", "updated_at"])

    try:
        if job.kind == "reporte":
            catalogo = REPORTES
        elif job.kind == "certificado":
            catalogo = CERTIFICADOS
        else:
            raise ValueError(f"KIND_NO_REGISTRADO: {job.kind}")
        if job.tipo not in catalogo:
            raise ValueError(f"TIPO_NO_REGISTRADO: {job.tipo}")

        registro = catalogo[job.tipo]
        columnas, filas, titulo = registro["query"](job.filtros, job.snapshot)

        max_rows = getattr(settings, "MAX_ROWS", 20000)
        if len(filas) > max_rows:
            raise ValueError("MAX_ROWS_EXCEDIDO")

        job.progreso = 50
        job.save(update_fields=["progreso", "updated_at"])

        storage_dir = Path(getattr(settings, "STORAGE_DIR", "storage/documents"))
        path = job_path(storage_dir, job.id, job.formato)

        institucion_meta = obtener_datos_institucion()
        cert_data = preparar_datos_certificado(job) if job.kind == "certificado" else None
        if cert_data:
            alumno_nombre = obtener_nombre_alumno(cert_data["payload"].get("alumno_id"))
            certificado_pdf = {
                "numero": cert_data["numero"],
                "hash": cert_data["hash_sha256"],
                "alumno": alumno_nombre,
            }
        else:
            certificado_pdf = None

        if job.formato == "pdf":
            build_pdf(
                path,
                titulo=titulo,
                columnas=columnas,
                filas=filas,
                institucion=institucion_meta.get("nombre", "Institucion Educativa"),
                certificado=certificado_pdf,
                filtros=job.filtros if job.kind == "reporte" else None,
                institucion_meta=institucion_meta,
            )
        else:
            build_xlsx(path, titulo=titulo, columnas=columnas, filas=filas)

        job.storage_path = str(path)
        job.checksum = sha256_file(path)
        job.total_filas = len(filas)
        job.progreso = 100
        job.estado = "listo"
        job.save(update_fields=[
            "storage_path", "checksum", "total_filas", "progreso", "estado", "updated_at"
        ])

        if job.kind == "certificado":
            emitir_certificado(job, cert_data=cert_data)

        logger.info(f"Job {job_id} finalizado exitosamente en {path}")

    except Exception as exc:
        logger.exception(f"Error procesando job {job_id}: {exc}")
        job.estado = "fallido"
        job.error_code = getattr(exc, "code", exc.__class__.__name__)
        job.error_message = str(exc)
        job.progreso = 0
        job.save(update_fields=["estado", "error_code", "error_message", "progreso", "updated_at"])


@shared_task
def limpiar_documentos_vencidos() -> int:
    """
    Tarea periodica de limpieza: elimina archivos fisicos y marca jobs vencidos (expires_at < now).
    """
    ahora = timezone.now()
    jobs_vencidos = DocumentJob.objects.filter(expires_at__lt=ahora, estado="listo")
    total_limpiados = 0

    for job in jobs_vencidos:
        if job.storage_path:
            p = Path(job.storage_path)
            try:
                if p.exists():
                    p.unlink()
            except OSError as err:
                logger.warning(f"No se pudo borrar archivo {p}: {err}")

        job.estado = "cancelado"
        job.error_message = "Documento purgado por expiracion de TTL"
        job.save(update_fields=["estado", "error_message", "updated_at"])
        total_limpiados += 1

    return total_limpiados
