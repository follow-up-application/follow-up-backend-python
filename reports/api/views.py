import json
from datetime import timedelta
from pathlib import Path
from django.conf import settings
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from reports.api.serializers import (
    AnularCertificadoSerializer,
    CertificadoVerificadoSerializer,
    JobCreatedSerializer,
    JobStatusSerializer,
)
from reports.models import Certificate, DocumentJob
from reports.permissions import ServiceTokenPermission
from reports.registry import CERTIFICADOS, FORMATOS_CERTIFICADO, FORMATOS_REPORTE, REPORTES
from reports.tasks import generar_documento


class CrearDocumentoView(APIView):
    permission_classes = [ServiceTokenPermission]

    def post(self, request, tipo: str, kind: str = "reporte"):
        catalogo = REPORTES if kind == "reporte" else CERTIFICADOS
        if tipo not in catalogo:
            return Response(
                {"error": {"code": "TIPO_NO_ENCONTRADO", "message": f"El tipo '{tipo}' no existe en {kind}s."}},
                status=status.HTTP_404_NOT_FOUND,
            )

        config_tipo = catalogo[tipo]
        serializer_class = config_tipo["serializer"]
        serializer = serializer_class(data=request.data, context={"kind": kind})
        serializer.is_valid(raise_exception=True)
        validated_data = serializer.validated_data.copy()

        formato = validated_data.pop("formato")
        solicitado_por = validated_data.pop("solicitadoPor")
        request_id = validated_data.pop("requestId", "")
        filtros = json.loads(json.dumps(validated_data, default=str))

        idempotency_key = getattr(request, "idempotency_key", "")
        request_hash = getattr(request, "request_hash", "")

        ttl_hours = getattr(settings, "DOCUMENT_TTL_HOURS", 72)
        expires_at = timezone.now() + timedelta(hours=ttl_hours)
        nombre_archivo = f"{tipo}-{timezone.now().strftime('%Y%m%d%H%M%S')}.{formato}"

        job, created = DocumentJob.objects.get_or_create(
            idempotency_key=idempotency_key,
            defaults={
                "kind": kind,
                "tipo": tipo,
                "formato": formato,
                "solicitado_por": solicitado_por,
                "request_id": request_id,
                "request_hash": request_hash,
                "filtros": filtros,
                "expires_at": expires_at,
                "nombre_archivo": nombre_archivo,
                "estado": "pendiente",
                "progreso": 0,
            },
        )

        if created:
            generar_documento.delay(str(job.id))

        response_serializer = JobCreatedSerializer(job)
        return Response(response_serializer.data, status=status.HTTP_202_ACCEPTED)


class DocumentoDetalleView(APIView):
    permission_classes = [ServiceTokenPermission]

    def get(self, request, id):
        job = get_object_or_404(DocumentJob, id=id)
        serializer = JobStatusSerializer(job)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request, id):
        # Cancelar job pendiente
        job = get_object_or_404(DocumentJob, id=id)
        if job.estado != "pendiente":
            return Response(
                {"error": {"code": "NO_CANCELABLE", "message": f"No se puede cancelar un job en estado '{job.estado}'."}},
                status=status.HTTP_400_BAD_REQUEST,
            )
        job.estado = "cancelado"
        job.save(update_fields=["estado", "updated_at"])
        return Response({"id": str(job.id), "estado": "cancelado"}, status=status.HTTP_200_OK)


class DocumentoDescargarView(APIView):
    permission_classes = [ServiceTokenPermission]

    def get(self, request, id):
        job = get_object_or_404(DocumentJob, id=id)
        if job.estado != "listo":
            return Response(
                {"error": {"code": "DOCUMENTO_NO_LISTO", "message": f"El documento no esta listo (estado: {job.estado})."}},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if job.expires_at < timezone.now():
            return Response(
                {"error": {"code": "DOCUMENTO_EXPIRADO", "message": "El documento ha expirado."}},
                status=status.HTTP_404_NOT_FOUND,
            )

        if not job.storage_path or not Path(job.storage_path).exists():
            return Response(
                {"error": {"code": "ARCHIVO_NO_ENCONTRADO", "message": "El archivo fisico no existe en disco."}},
                status=status.HTTP_404_NOT_FOUND,
            )

        content_type = "application/pdf" if job.formato == "pdf" else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        file_handle = open(job.storage_path, "rb")
        filename = job.nombre_archivo or f"{job.tipo}-{job.id}.{job.formato}"

        response = FileResponse(file_handle, content_type=content_type, as_attachment=True, filename=filename)
        return response


class DocumentoTiposView(APIView):
    permission_classes = [ServiceTokenPermission]

    def get(self, request):
        reportes_info = {
            tipo: {"titulo": cfg["titulo"], "formatos": sorted(list(FORMATOS_REPORTE))}
            for tipo, cfg in REPORTES.items()
        }
        certificados_info = {
            tipo: {"titulo": cfg["titulo"], "formatos": sorted(list(FORMATOS_CERTIFICADO))}
            for tipo, cfg in CERTIFICADOS.items()
        }
        return Response({"reportes": reportes_info, "certificados": certificados_info}, status=status.HTTP_200_OK)


class CertificadoVerificarView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        numero = request.query_params.get("numero")
        hash_sha256 = request.query_params.get("hash")

        if not numero or not hash_sha256:
            return Response(
                {"error": {"code": "PARAMETROS_FALTANTES", "message": "Se requieren los parametros 'numero' y 'hash'."}},
                status=status.HTTP_400_BAD_REQUEST,
            )

        cert = Certificate.objects.filter(numero=numero, hash_sha256=hash_sha256).first()
        if not cert:
            return Response(
                {"error": {"code": "CERTIFICADO_NO_ENCONTRADO", "message": "El certificado no existe o los datos de verificacion son invalidos."}},
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = CertificadoVerificadoSerializer(cert)
        return Response(serializer.data, status=status.HTTP_200_OK)


class CertificadoAnularView(APIView):
    permission_classes = [ServiceTokenPermission]

    def post(self, request, id):
        cert = get_object_or_404(Certificate, id=id)
        serializer = AnularCertificadoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        if cert.anulado:
            return Response(
                {"error": {"code": "YA_ANULADO", "message": "El certificado ya se encontraba anulado."}},
                status=status.HTTP_400_BAD_REQUEST,
            )

        cert.anulado = True
        cert.anulado_en = timezone.now()
        cert.motivo_anulacion = serializer.validated_data["motivo"]
        cert.save(update_fields=["anulado", "anulado_en", "motivo_anulacion"])

        return Response({
            "id": str(cert.id),
            "numero": cert.numero,
            "anulado": True,
            "anulado_en": cert.anulado_en,
            "motivo": cert.motivo_anulacion,
        }, status=status.HTTP_200_OK)
