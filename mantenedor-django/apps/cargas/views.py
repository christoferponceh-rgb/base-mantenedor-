"""
API de carga masiva.

POST /api/v1/cargas/                      sube el archivo (multipart: archivo, modalidad) -> vista previa
POST /api/v1/cargas/<id>/confirmar/       guarda las filas válidas
POST /api/v1/cargas/<id>/descartar/       descarta el lote sin guardar
GET  /api/v1/cargas/                      lotes del usuario (o todos, para admin NUAM)
GET  /api/v1/cargas/<id>/                 resumen e informe de errores del lote
GET  /api/v1/cargas/plantilla/?modalidad=FACTORES|MONTOS   descarga la plantilla oficial
"""
from django.http import HttpResponse
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.auditoria.models import LoteCarga
from apps.calificaciones.calculo import ErrorNegocio
from apps.cuentas.permisos import PuedeCargar

from . import servicios
from .lectores import plantilla_csv


class CargaView(APIView):
    permission_classes = [PuedeCargar]
    parser_classes = [MultiPartParser]

    def get(self, request):
        qs = LoteCarga.objects.all()
        if not request.user.es_admin_nuam:
            qs = qs.filter(id_institucion=request.user.institucion_id)
        return Response([
            {"id_lote": l.pk, "nombre_archivo": l.nombre_archivo, "modalidad": l.modalidad, "estado": l.estado,
             "usuario": l.usuario, "institucion": l.id_institucion, "insertadas": l.insertadas,
             "actualizadas": l.actualizadas, "rechazadas": l.filas_rechazadas, "creado_en": l.creado_en}
            for l in qs[:100]
        ])

    def post(self, request):
        archivo = request.FILES.get("archivo")
        if archivo is None:
            raise ErrorNegocio("ERR_REQUIRED_FIELD", "Debe adjuntar un archivo en el campo 'archivo'.", 400)
        resultado = servicios.previsualizar(request.user, archivo, request.data.get("modalidad", "FACTORES"))
        return Response(resultado, status=201)


class LoteView(APIView):
    permission_classes = [PuedeCargar]

    def get(self, request, pk):
        lote = LoteCarga.objects.filter(pk=pk).first()
        if lote is None or (not request.user.es_admin_nuam and lote.id_institucion != request.user.institucion_id):
            raise ErrorNegocio("ERR_NOT_FOUND", "El lote no existe.", 404)
        return Response(servicios.resumen_lote(lote))


class ConfirmarView(APIView):
    permission_classes = [PuedeCargar]

    def post(self, request, pk):
        return Response(servicios.confirmar(request.user, pk))


class DescartarView(APIView):
    permission_classes = [PuedeCargar]

    def post(self, request, pk):
        return Response(servicios.descartar(request.user, pk))


class PlantillaView(APIView):
    permission_classes = [PuedeCargar]

    def get(self, request):
        modalidad = request.query_params.get("modalidad", "FACTORES").upper()
        if modalidad not in ("FACTORES", "MONTOS"):
            raise ErrorNegocio("ERR_INVALID_MODE", "La modalidad debe ser FACTORES o MONTOS.", 400)
        resp = HttpResponse(plantilla_csv(modalidad), content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = f'attachment; filename="plantilla_{modalidad.lower()}.csv"'
        return resp
