"""
Serializadores: convierten entre JSON y objetos Python.

- CalificacionEntradaSerializer: valida lo que envía el navegador. NO tiene campo
  de dueño ni de origen: el dueño lo pone siempre el servidor (CP-SEC-03,
  asignación masiva). Si el navegador manda "propietario", se ignora.
- CalificacionSalidaSerializer: lo que devuelve la API.
"""
from rest_framework import serializers

from .models import CAMPOS_FACTOR, CAMPOS_MONTO, Calificacion
from .servicios import MODO_FACTORES, MODO_MONTOS, DatosCalificacion


class CalificacionEntradaSerializer(serializers.Serializer):
    ejercicio = serializers.IntegerField(min_value=2000, max_value=2100)
    mercado = serializers.CharField(max_length=3)
    instrumento = serializers.CharField(max_length=50)
    secuencia_evento = serializers.IntegerField(min_value=1)
    fecha_pago = serializers.DateField()
    descripcion = serializers.CharField(max_length=50, required=False, allow_blank=True, default="")
    numero_dividendo = serializers.IntegerField(min_value=0, required=False, default=0)
    tipo_sociedad = serializers.ChoiceField(choices=["", "A", "C"], required=False, default="")
    modo = serializers.ChoiceField(choices=[MODO_MONTOS, MODO_FACTORES])
    montos = serializers.DictField(child=serializers.CharField(allow_blank=True, allow_null=True),
                                   required=False, default=dict)
    factores = serializers.DictField(child=serializers.CharField(allow_blank=True, allow_null=True),
                                     required=False, default=dict)
    instrumento_no_inscrito = serializers.BooleanField(required=False, default=False)
    descripcion_instrumento = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")
    version = serializers.IntegerField(required=False, allow_null=True)

    def validate_montos(self, valor):
        desconocidos = set(valor) - set(CAMPOS_MONTO)
        if desconocidos:
            raise serializers.ValidationError(f"Campos de monto desconocidos: {sorted(desconocidos)}")
        return valor

    def validate_factores(self, valor):
        desconocidos = set(valor) - set(CAMPOS_FACTOR)
        if desconocidos:
            raise serializers.ValidationError(f"Campos de factor desconocidos: {sorted(desconocidos)}")
        return valor

    def a_datos(self):
        d = self.validated_data
        return DatosCalificacion(
            ejercicio=d["ejercicio"], mercado=d["mercado"], instrumento=d["instrumento"],
            secuencia_evento=d["secuencia_evento"], fecha_pago=d["fecha_pago"], modo=d["modo"],
            descripcion=d.get("descripcion", ""), numero_dividendo=d.get("numero_dividendo", 0),
            tipo_sociedad=d.get("tipo_sociedad", ""), montos=d.get("montos") or {},
            factores=d.get("factores") or {}, instrumento_no_inscrito=d.get("instrumento_no_inscrito", False),
            descripcion_instrumento=d.get("descripcion_instrumento", ""),
        )


class CalculoSerializer(serializers.Serializer):
    montos = serializers.DictField(child=serializers.CharField(allow_blank=True, allow_null=True))


class CalificacionSalidaSerializer(serializers.ModelSerializer):
    propietario = serializers.CharField(source="propietario_id")
    propietario_nombre = serializers.CharField(source="propietario.nombre")
    origen = serializers.CharField()
    mercado = serializers.CharField(source="mercado_id")
    instrumento = serializers.CharField(source="instrumento.codigo_instrumento")
    instrumento_inscrito = serializers.BooleanField(source="instrumento.inscrito")
    metodo_actualizacion_nombre = serializers.CharField(source="get_metodo_actualizacion_display")
    modificado_por = serializers.CharField(source="modificado_por.username")
    factores = serializers.SerializerMethodField()
    suma_8_19 = serializers.SerializerMethodField()
    montos = serializers.SerializerMethodField()
    puede_editar = serializers.SerializerMethodField()

    class Meta:
        model = Calificacion
        fields = [
            "id", "propietario", "propietario_nombre", "origen", "ejercicio", "mercado", "instrumento",
            "instrumento_inscrito", "secuencia_evento", "fecha_pago", "descripcion", "numero_dividendo",
            "tipo_sociedad", "metodo_actualizacion", "metodo_actualizacion_nombre", "version",
            "id_lote", "creado_en", "modificado_en", "modificado_por", "factores", "suma_8_19", "montos",
            "puede_editar",
        ]

    def get_factores(self, obj):
        return {c: f"{getattr(obj, c):.8f}" for c in CAMPOS_FACTOR}

    def get_suma_8_19(self, obj):
        return f"{obj.suma_base():.8f}"

    def get_montos(self, obj):
        if not self.context.get("con_montos"):
            return None
        m = getattr(obj, "montos", None)  # None si la calificación no tiene montos
        if m is None:
            return None
        return {c: (None if v is None else f"{v:f}") for c, v in m.montos().items()}

    def get_puede_editar(self, obj):
        u = self.context["request"].user
        return (u.es_corredor or u.es_admin_nuam) and obj.propietario_id == u.institucion_id
