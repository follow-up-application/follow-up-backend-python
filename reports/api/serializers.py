from rest_framework import serializers
from reports.models import Certificate, DocumentJob


class JobCreatedSerializer(serializers.ModelSerializer):
    expiresAt = serializers.DateTimeField(source="expires_at")
    url = serializers.SerializerMethodField()

    class Meta:
        model = DocumentJob
        fields = ["id", "tipo", "formato", "estado", "progreso", "url", "expiresAt"]

    def get_url(self, obj) -> str:
        return f"/api/v1/documentos/{obj.id}/descargar"


class JobStatusSerializer(serializers.ModelSerializer):
    expiresAt = serializers.DateTimeField(source="expires_at")
    totalFilas = serializers.IntegerField(source="total_filas")
    nombreArchivo = serializers.CharField(source="nombre_archivo")
    errorCode = serializers.CharField(source="error_code", allow_blank=True)
    errorMessage = serializers.CharField(source="error_message", allow_blank=True)
    url = serializers.SerializerMethodField()

    class Meta:
        model = DocumentJob
        fields = [
            "id",
            "tipo",
            "formato",
            "estado",
            "progreso",
            "nombreArchivo",
            "checksum",
            "totalFilas",
            "url",
            "errorCode",
            "errorMessage",
            "expiresAt",
            "created_at",
            "updated_at",
        ]

    def get_url(self, obj) -> str:
        return f"/api/v1/documentos/{obj.id}/descargar"


class CertificadoVerificadoSerializer(serializers.ModelSerializer):
    fecha = serializers.DateTimeField(source="emitido_en")
    vigente = serializers.SerializerMethodField()
    alumno = serializers.SerializerMethodField()

    class Meta:
        model = Certificate
        fields = ["numero", "tipo", "alumno", "fecha", "vigente"]

    def get_vigente(self, obj) -> bool:
        return not obj.anulado

    def get_alumno(self, obj) -> str:
        # Devuelve el identificador del payload de emision
        return str(obj.payload.get("alumno_id", obj.alumno_id))


class AnularCertificadoSerializer(serializers.Serializer):
    motivo = serializers.CharField(max_length=500, required=True, allow_blank=False)
