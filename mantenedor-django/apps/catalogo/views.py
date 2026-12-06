"""Catálogos de solo lectura para llenar filtros y formularios."""
from django.db.models import Q
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.cuentas.models import Institucion

from .models import Instrumento, Mercado


class MercadoSerializer(serializers.ModelSerializer):
    class Meta:
        model = Mercado
        fields = ["codigo_mercado", "nombre"]


class InstrumentoSerializer(serializers.ModelSerializer):
    inscrito = serializers.BooleanField(read_only=True)

    class Meta:
        model = Instrumento
        fields = ["id", "mercado", "codigo_instrumento", "descripcion", "inscrito"]


class MercadosView(APIView):
    def get(self, request):
        return Response(MercadoSerializer(Mercado.objects.filter(activo=True), many=True).data)


class InstrumentosView(APIView):
    """Instrumentos inscritos (Bolsa) + los no inscritos de la propia corredora."""

    def get(self, request):
        u = request.user
        qs = Instrumento.objects.filter(activo=True).select_related("propietario")
        if u.es_corredor:
            qs = qs.filter(Q(propietario__tipo_institucion=Institucion.BOLSA) | Q(propietario_id=u.institucion_id))
        mercado = request.query_params.get("mercado")
        if mercado:
            qs = qs.filter(mercado_id=mercado)
        return Response(InstrumentoSerializer(qs[:2000], many=True).data)
