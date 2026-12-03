import shutil
import tempfile
import uuid
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from reports.models import Certificate, DocumentJob
from reports.tasks import generar_documento


def crear_job(**overrides):
    data = {
        "kind": "reporte",
        "tipo": "asistencia",
        "formato": "pdf",
        "solicitado_por": uuid.uuid4(),
        "request_hash": "a" * 64,
        "idempotency_key": uuid.uuid4().hex,
        "filtros": {},
        "expires_at": timezone.now() + timedelta(hours=1),
    }
    data.update(overrides)
    return DocumentJob.objects.create(**data)


class DocumentJobModelTests(TestCase):
    def test_default_kind_es_reporte(self):
        job = crear_job()

        self.assertEqual(job.kind, "reporte")


class GenerarDocumentoTests(TestCase):
    def setUp(self):
        self.storage_dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.storage_dir, ignore_errors=True)
        self.override_storage = override_settings(STORAGE_DIR=self.storage_dir)
        self.override_storage.enable()
        self.addCleanup(self.override_storage.disable)

    def test_reporte_con_tipo_de_certificado_usa_catalogo_de_reportes(self):
        job = crear_job(kind="reporte", tipo="asistencia")

        with (
            mock.patch(
                "reports.tasks.REPORTES",
                {"asistencia": {"query": lambda filtros, snapshot: ([], [], "Reporte"), "titulo": "Reporte"}},
            ),
            mock.patch(
                "reports.tasks.CERTIFICADOS",
                {
                    "asistencia": {
                        "query": lambda filtros, snapshot: ([], [], "Constancia"),
                        "titulo": "Constancia",
                    }
                },
            ),
            mock.patch("reports.tasks.build_pdf") as build_pdf,
            mock.patch("reports.tasks.sha256_file", return_value="checksum"),
        ):
            generar_documento.apply(args=[str(job.id)], throw=True)

        job.refresh_from_db()
        self.assertEqual(job.estado, "listo")
        self.assertEqual(build_pdf.call_args.kwargs["titulo"], "Reporte")
        self.assertFalse(Certificate.objects.filter(job=job).exists())

    def test_certificado_usa_catalogo_de_certificados_y_emite_certificado(self):
        alumno_id = uuid.uuid4()
        ciclo_id = uuid.uuid4()
        job = crear_job(
            kind="certificado",
            tipo="asistencia",
            filtros={"alumnoId": str(alumno_id), "cicloLectivoId": str(ciclo_id)},
        )

        with (
            mock.patch(
                "reports.tasks.REPORTES",
                {"asistencia": {"query": lambda filtros, snapshot: ([], [], "Reporte"), "titulo": "Reporte"}},
            ),
            mock.patch(
                "reports.tasks.CERTIFICADOS",
                {
                    "asistencia": {
                        "query": lambda filtros, snapshot: ([], [], "Constancia"),
                        "titulo": "Constancia",
                    }
                },
            ),
            mock.patch("reports.tasks.build_pdf") as build_pdf,
            mock.patch("reports.tasks.sha256_file", return_value="checksum"),
        ):
            generar_documento.apply(args=[str(job.id)], throw=True)

        job.refresh_from_db()
        certificado = Certificate.objects.get(job=job)
        self.assertEqual(job.estado, "listo")
        self.assertEqual(build_pdf.call_args.kwargs["titulo"], "Constancia")
        self.assertEqual(certificado.alumno_id, alumno_id)
        self.assertEqual(certificado.ciclo_lectivo_id, ciclo_id)


@override_settings(SERVICE_TOKEN="test-service-token")
class CrearDocumentoViewTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.headers = {
            "HTTP_X_SERVICE_TOKEN": "test-service-token",
            "HTTP_IDEMPOTENCY_KEY": uuid.uuid4().hex,
        }

    @mock.patch("reports.api.views.generar_documento.delay")
    def test_post_reporte_guarda_kind_reporte(self, delay):
        response = self.client.post(
            "/api/v1/reportes/asistencia",
            {
                "formato": "pdf",
                "solicitadoPor": str(uuid.uuid4()),
                "cicloLectivoId": str(uuid.uuid4()),
                "desde": "2026-01-01",
                "hasta": "2026-12-31",
            },
            format="json",
            **self.headers,
        )

        self.assertEqual(response.status_code, 202)
        job = DocumentJob.objects.get(idempotency_key=self.headers["HTTP_IDEMPOTENCY_KEY"])
        self.assertEqual(job.kind, "reporte")
        delay.assert_called_once_with(str(job.id))

    @mock.patch("reports.api.views.generar_documento.delay")
    def test_post_certificado_con_tipo_solapado_guarda_kind_certificado(self, delay):
        response = self.client.post(
            "/api/v1/certificados/asistencia",
            {
                "formato": "pdf",
                "solicitadoPor": str(uuid.uuid4()),
                "alumnoId": str(uuid.uuid4()),
                "cicloLectivoId": str(uuid.uuid4()),
                "desde": "2026-01-01",
                "hasta": "2026-12-31",
            },
            format="json",
            **self.headers,
        )

        self.assertEqual(response.status_code, 202)
        job = DocumentJob.objects.get(idempotency_key=self.headers["HTTP_IDEMPOTENCY_KEY"])
        self.assertEqual(job.kind, "certificado")
        delay.assert_called_once_with(str(job.id))
