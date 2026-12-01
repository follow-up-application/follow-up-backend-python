from django.urls import path

from reports.api.views import (
    CertificadoAnularView,
    CertificadoVerificarView,
    CrearDocumentoView,
    DocumentoDescargarView,
    DocumentoDetalleView,
    DocumentoTiposView,
)

urlpatterns = [
    # Catalogo de tipos soportados (ruta fija arriba de <uuid:id>)
    path("documentos/tipos", DocumentoTiposView.as_view(), name="documento-tipos"),
    path("documentos/<uuid:id>", DocumentoDetalleView.as_view(), name="documento-detalle"),
    path("documentos/<uuid:id>/descargar", DocumentoDescargarView.as_view(), name="documento-descargar"),
    path("documentos/<uuid:id>/cancelar", DocumentoDetalleView.as_view(), name="documento-cancelar"),

    # Verificacion publica (QR) y anulacion (rutas fijas/especificas arriba de <str:tipo>)
    path("certificados/verificar", CertificadoVerificarView.as_view(), name="certificado-verificar"),
    path("certificados/<uuid:id>/anular", CertificadoAnularView.as_view(), name="certificado-anular"),

    # Creacion asincrona de reportes y certificados
    path("reportes/<str:tipo>", CrearDocumentoView.as_view(), {"kind": "reporte"}, name="crear-reporte"),
    path("certificados/<str:tipo>", CrearDocumentoView.as_view(), {"kind": "certificado"}, name="crear-certificado"),
]
