"""
API de la bitácora de auditoría (HU-09). Solo lectura: PUT, PATCH y DELETE
responden 405 (CP-INT-01).

GET /api/v1/auditoria/eventos/            filtros: usuario, instrumento, fecha_desde, fecha_hasta,
                                          operacion, id_lote, formato=csv (exportar)
GET /api/v1/auditoria/eventos/<id>/
GET /api/v1/auditoria/consultas/          consultas hechas por auditores (solo admin NUAM)
GET /api/v1/auditoria/verificar/          verifica la cadena de hashes (admin NUAM y auditor)

Visibilidad:
- Auditor: bitácora completa. Cada consulta suya queda registrada en
  auditoria_consulta antes de entregar los datos.
- Admin NUAM: bitácora completa (configurable: ADMIN_VE_BITACORA).
- Corredor: eventos de datos de la Bolsa y de su propia corredora
  (configurable: CORREDOR_VE_BITACORA).
"""
import csv
import json

from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.cuentas.models import Institucion
from apps.cuentas.permisos import EsAdminNuam, PuedeVerBitacora

from .models import ConsultaAuditoria, EventoAuditoria
from .verificacion import verificar_cadena

FILTROS = ("usuario", "instrumento", "fecha_desde", "fecha_hasta", "operacion", "id_lote")


class EventoSerializer(serializers.ModelSerializer):
    class Meta:
        model = EventoAuditoria
        fields = "__all__"


def _ip(request):
    return (request.META.get("REMOTE_ADDR") or "")[:45]


class EventoViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    serializer_class = EventoSerializer
    permission_classes = [PuedeVerBitacora]

    def get_queryset(self):
        u = self.request.user
        qs = EventoAuditoria.objects.all()
        if u.es_corredor:
            bolsa = Institucion.objects.filter(tipo_institucion=Institucion.BOLSA).values_list("pk", flat=True)
            qs = qs.filter(Q(id_propietario_dato=u.institucion_id) | Q(id_propietario_dato__in=list(bolsa)))
        p = self.request.query_params
        if p.get("usuario"):
            qs = qs.filter(usuario__icontains=p["usuario"])
        if p.get("instrumento"):
            qs = qs.filter(codigo_instrumento__icontains=p["instrumento"])
        if p.get("fecha_desde"):
            qs = qs.filter(ocurrido_en__date__gte=p["fecha_desde"])
        if p.get("fecha_hasta"):
            qs = qs.filter(ocurrido_en__date__lte=p["fecha_hasta"])
        if p.get("operacion"):
            qs = qs.filter(operacion=p["operacion"].upper())
        if p.get("id_lote"):
            qs = qs.filter(id_lote=p["id_lote"])
        return qs

    def _registrar_consulta(self, resultados):
        u = self.request.user
        if u.es_auditor:
            filtros = {k: self.request.query_params.get(k) for k in FILTROS + ("formato", "page")
                       if self.request.query_params.get(k)}
            if self.kwargs.get("pk"):
                filtros["id_evento"] = self.kwargs["pk"]
            ConsultaAuditoria.objects.create(
                usuario=u.username, rol=u.rol, filtros=json.dumps(filtros, ensure_ascii=False),
                resultados=resultados, ip=_ip(self.request),
            )

    def list(self, request, *args, **kwargs):
        qs = self.get_queryset()
        with transaction.atomic():  # primero se registra la consulta, luego se entregan los datos
            total = qs.count()
            self._registrar_consulta(total)
            if request.query_params.get("formato") == "csv":
                return self._exportar_csv(qs)
            return super().list(request, *args, **kwargs)

    def retrieve(self, request, *args, **kwargs):
        with transaction.atomic():
            self._registrar_consulta(1)
            return super().retrieve(request, *args, **kwargs)

    def _exportar_csv(self, qs):
        resp = HttpResponse(content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = 'attachment; filename="bitacora_auditoria.csv"'
        resp.write("﻿")
        w = csv.writer(resp)
        campos = ["id_evento", "ocurrido_en", "usuario", "rol", "id_institucion_usuario", "metodo", "id_lote",
                  "tabla", "operacion", "id_propietario_dato", "clave_registro", "codigo_instrumento",
                  "valores_antes", "valores_despues", "hash_anterior", "hash_evento"]
        w.writerow(campos)
        for e in qs.iterator():
            w.writerow([getattr(e, c) for c in campos])
        return resp


class ConsultaSerializer(serializers.ModelSerializer):
    class Meta:
        model = ConsultaAuditoria
        fields = "__all__"


class ConsultaViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """Los administradores NUAM ven cada consulta que hizo un auditor (testigos)."""

    serializer_class = ConsultaSerializer
    permission_classes = [EsAdminNuam]
    queryset = ConsultaAuditoria.objects.all()


class VerificarView(APIView):
    def get(self, request):
        u = request.user
        if not (u.es_auditor or u.es_admin_nuam):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("Solo el auditor o el administrador NUAM pueden verificar la cadena.")
        return Response(verificar_cadena())
