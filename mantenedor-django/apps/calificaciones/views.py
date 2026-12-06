"""
API de calificaciones.

GET    /api/v1/calificaciones/              lista con filtros (HU-01, RF-06)
POST   /api/v1/calificaciones/              alta manual (HU-02, HU-03, HU-04)
GET    /api/v1/calificaciones/<id>/         detalle (incluye montos)
PUT    /api/v1/calificaciones/<id>/         modificación (HU-05)
DELETE /api/v1/calificaciones/<id>/         baja (HU-05)
GET    /api/v1/calificaciones/<id>/historial/  versiones anteriores (RF-07)
POST   /api/v1/calificaciones/calcular/     calcula factores desde montos sin guardar (botón "Calcular")

Filtros de la lista: ejercicio, mercado, instrumento, origen (BOLSA|CORREDOR),
metodo (MANUAL|CARGA), fecha_desde, fecha_hasta, propietario (solo admin/auditor).
"""
from rest_framework import status
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response

from apps.auditoria.contexto import contexto_bd
from apps.cuentas.models import Institucion
from apps.cuentas.permisos import PuedeOperar

from .calculo import ErrorNegocio, calcular_factores
from .models import Calificacion, CalificacionHistorial
from .serializers import CalculoSerializer, CalificacionEntradaSerializer, CalificacionSalidaSerializer
from .servicios import (calificaciones_visibles, eliminar_calificacion, guardar_calificacion,
                        obtener_para_lectura)


def _filtrar(qs, params, usuario):
    if params.get("ejercicio"):
        qs = qs.filter(ejercicio=params["ejercicio"])
    if params.get("mercado"):
        qs = qs.filter(mercado_id=params["mercado"])
    if params.get("instrumento"):
        qs = qs.filter(instrumento__codigo_instrumento__icontains=params["instrumento"].strip())
    origen = (params.get("origen") or "").upper()
    if origen == "BOLSA":
        qs = qs.filter(propietario__tipo_institucion=Institucion.BOLSA)
    elif origen == "CORREDOR":
        qs = qs.filter(propietario__tipo_institucion=Institucion.CORREDORA)
    if params.get("metodo"):
        qs = qs.filter(metodo_actualizacion=params["metodo"].upper())
    if params.get("fecha_desde"):
        qs = qs.filter(fecha_pago__gte=params["fecha_desde"])
    if params.get("fecha_hasta"):
        qs = qs.filter(fecha_pago__lte=params["fecha_hasta"])
    if params.get("propietario") and not usuario.es_corredor:
        qs = qs.filter(propietario_id=params["propietario"])
    return qs


class CalificacionListaView(GenericAPIView):
    permission_classes = [PuedeOperar]
    serializer_class = CalificacionSalidaSerializer

    def get(self, request):
        qs = _filtrar(calificaciones_visibles(request.user), request.query_params, request.user)
        pagina = self.paginate_queryset(qs)
        datos = CalificacionSalidaSerializer(pagina, many=True, context={"request": request}).data
        return self.get_paginated_response(datos)

    def post(self, request):
        entrada = CalificacionEntradaSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        with contexto_bd(request.user, metodo=Calificacion.MANUAL):
            cal, _, avisos = guardar_calificacion(
                request.user, entrada.a_datos(), Calificacion.MANUAL, solo_crear=True
            )
        cal = Calificacion.objects.select_related("propietario", "mercado", "instrumento").get(pk=cal.pk)
        datos = CalificacionSalidaSerializer(cal, context={"request": request, "con_montos": True}).data
        datos["avisos"] = avisos
        return Response(datos, status=status.HTTP_201_CREATED)


class CalificacionDetalleView(GenericAPIView):
    permission_classes = [PuedeOperar]
    serializer_class = CalificacionSalidaSerializer

    def get(self, request, pk):
        cal = obtener_para_lectura(request.user, pk)
        return Response(CalificacionSalidaSerializer(cal, context={"request": request, "con_montos": True}).data)

    def put(self, request, pk):
        cal = obtener_para_lectura(request.user, pk)
        entrada = CalificacionEntradaSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        with contexto_bd(request.user, metodo=Calificacion.MANUAL):
            cal, _, avisos = guardar_calificacion(
                request.user, entrada.a_datos(), Calificacion.MANUAL, instancia=cal,
                version_esperada=entrada.validated_data.get("version"),
            )
        cal = Calificacion.objects.select_related("propietario", "mercado", "instrumento").get(pk=cal.pk)
        datos = CalificacionSalidaSerializer(cal, context={"request": request, "con_montos": True}).data
        datos["avisos"] = avisos
        return Response(datos)

    def delete(self, request, pk):
        cal = obtener_para_lectura(request.user, pk)
        with contexto_bd(request.user, metodo=Calificacion.MANUAL):
            eliminar_calificacion(request.user, cal)
        return Response(status=status.HTTP_204_NO_CONTENT)


class CalificacionHistorialView(GenericAPIView):
    permission_classes = [PuedeOperar]

    def get(self, request, pk):
        cal = obtener_para_lectura(request.user, pk)
        filas = CalificacionHistorial.objects.filter(
            id_propietario_dato=cal.propietario_id, ejercicio=cal.ejercicio,
            codigo_mercado=cal.mercado_id, codigo_instrumento=cal.instrumento.codigo_instrumento,
            secuencia_evento=cal.secuencia_evento,
        )[:100]
        return Response([
            {"version": h.version, "operacion": h.operacion, "vigente_desde": h.vigente_desde,
             "vigente_hasta": h.vigente_hasta, "cambiado_por": h.cambiado_por, "datos": h.datos}
            for h in filas
        ])


class CalcularView(GenericAPIView):
    """Botón 'Calcular' (HU-03): devuelve factores sin guardar nada."""

    permission_classes = [PuedeOperar]

    def post(self, request):
        s = CalculoSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        r = calcular_factores(s.validated_data["montos"])
        excede = r.suma_8_19 > 1
        return Response({
            "base": f"{r.base:f}",
            "factores": {k: f"{v:.8f}" for k, v in r.factores.items()},
            "suma_8_19": f"{r.suma_8_19:.8f}",
            "suma_valida": not excede,
            "avisos": r.avisos + ([{"codigo": "ERR_SUM_EXCEEDED",
                                    "mensaje": "La suma de los factores 8 al 19 supera 1.00000000."}]
                                  if excede else []),
        })
