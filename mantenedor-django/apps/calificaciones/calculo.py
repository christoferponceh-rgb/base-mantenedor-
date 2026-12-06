"""
Motor de cálculo de factores tributarios (HU-03, RF-05).

Regla: cada factor = monto de esa columna / suma de los montos 8 a 19,
redondeado a 8 decimales con ROUND_HALF_UP (0,5 sube).

Se usa decimal.Decimal en todo el cálculo: nunca números de punto flotante,
para no perder precisión.

Este módulo no toca la base de datos: recibe números y devuelve números. Así
se puede probar de forma aislada y se reutiliza en el ingreso manual y en la
carga masiva.
"""
from dataclasses import dataclass, field
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal, InvalidOperation

from django.conf import settings

from .models import CAMPOS_FACTOR, CAMPOS_FACTOR_BASE, CAMPOS_MONTO, NUMEROS_BASE

OCHO_DECIMALES = Decimal("0.00000001")
UNO = Decimal("1")
CERO = Decimal("0")

_MODOS = {"ROUND_HALF_UP": ROUND_HALF_UP, "ROUND_HALF_EVEN": ROUND_HALF_EVEN}


def modo_redondeo():
    return _MODOS[settings.MANTENEDOR["REDONDEO"]]


def redondear(valor: Decimal) -> Decimal:
    return valor.quantize(OCHO_DECIMALES, rounding=modo_redondeo())


class ErrorNegocio(Exception):
    """Error de una regla de negocio, con código del informe (ej. ERR_SUM_EXCEEDED)."""

    def __init__(self, codigo, mensaje, estado_http=400, diagnostico=None, campo=None):
        super().__init__(mensaje)
        self.codigo = codigo
        self.mensaje = mensaje
        self.estado_http = estado_http
        self.diagnostico = diagnostico or {}
        self.campo = campo


@dataclass
class ResultadoCalculo:
    factores: dict
    base: Decimal
    suma_8_19: Decimal
    avisos: list = field(default_factory=list)


def a_decimal(valor, campo):
    """Convierte texto o número a Decimal. Acepta coma o punto decimal."""
    if valor is None or valor == "":
        return None
    if isinstance(valor, Decimal):
        return valor
    texto = str(valor).strip().replace(" ", "")
    if "," in texto and "." not in texto:
        texto = texto.replace(",", ".")
    try:
        numero = Decimal(texto)
    except InvalidOperation:
        raise ErrorNegocio(
            "ERR_CSV_DATA_CORRUPTION",
            f"El valor '{valor}' del campo {campo} no es un número válido. "
            "Quite símbolos como $ o puntos de miles.",
            422, campo=campo,
        )
    if not numero.is_finite():
        raise ErrorNegocio("ERR_CSV_DATA_CORRUPTION", f"El campo {campo} no es un número finito.", 422, campo=campo)
    return numero


def calcular_factores(montos: dict) -> ResultadoCalculo:
    """
    Calcula los 30 factores a partir de los montos.

    montos: {'monto_08': Decimal|None, ..., 'monto_37': ...}. Un monto vacío
    cuenta como 0.
    """
    valores = {}
    for campo in CAMPOS_MONTO:
        v = a_decimal(montos.get(campo), campo)
        if v is not None and v < 0:
            raise ErrorNegocio("ERR_NEGATIVE_AMOUNT", f"El {campo} no puede ser negativo.", 422, campo=campo)
        valores[campo] = v if v is not None else CERO

    base = sum((valores[f"monto_{n:02d}"] for n in NUMEROS_BASE), CERO)
    avisos = []

    if base == 0:
        # ERR_ZERO_BASE (informativo): no se puede dividir por cero, los
        # factores quedan en 0.00000000.
        factores = {c: Decimal("0.00000000") for c in CAMPOS_FACTOR}
        avisos.append({
            "codigo": "ERR_ZERO_BASE",
            "mensaje": "La suma de los montos 8 a 19 es cero: los factores quedan en 0.00000000.",
        })
    else:
        factores = {}
        for campo_monto, campo_factor in zip(CAMPOS_MONTO, CAMPOS_FACTOR):
            factores[campo_factor] = redondear(valores[campo_monto] / base)

    suma = sum((factores[c] for c in CAMPOS_FACTOR_BASE), CERO)
    return ResultadoCalculo(factores=factores, base=base, suma_8_19=suma, avisos=avisos)


def validar_factores(factores: dict) -> Decimal:
    """
    Valida factores ingresados directamente o calculados (HU-03/HU-04):
    - cada factor entre 0 y 1, con como máximo 8 decimales;
    - suma de factores 8 a 19 <= 1.
    Devuelve la suma 8 a 19. Lanza ErrorNegocio si algo falla.
    """
    limpios = {}
    for campo in CAMPOS_FACTOR:
        v = a_decimal(factores.get(campo), campo)
        if v is None:
            v = CERO
        if v.as_tuple().exponent < -8:
            raise ErrorNegocio(
                "ERR_INVALID_PRECISION",
                f"El {campo} tiene más de 8 decimales ({v}). Use el formato 0.00000000.",
                400, campo=campo,
            )
        if v < 0 or v > 1:
            raise ErrorNegocio(
                "ERR_FACTOR_OUT_OF_RANGE", f"El {campo} debe estar entre 0 y 1 (valor: {v}).", 422, campo=campo
            )
        limpios[campo] = v.quantize(OCHO_DECIMALES)

    suma = sum((limpios[c] for c in CAMPOS_FACTOR_BASE), CERO)
    if suma > UNO:
        raise ErrorNegocio(
            "ERR_SUM_EXCEEDED",
            "La suma de los factores 8 al 19 supera 1.00000000. Revise los montos o factores de ese bloque.",
            422,
            diagnostico={"suma_obtenida": str(suma), "limite": "1.00000000", "exceso": str(suma - UNO)},
        )
    factores.update(limpios)
    return suma
