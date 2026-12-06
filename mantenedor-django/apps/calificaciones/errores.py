"""
Manejo estandarizado de errores (RFC 7807, "Problem Details").

Toda respuesta de error de la API tiene la misma forma:
{
  "type": "about:blank",
  "codigo": "ERR_SUM_EXCEEDED",
  "title": "Regla de negocio incumplida",
  "status": 422,
  "detail": "La suma de los factores 8 al 19 supera 1.00000000...",
  "instance": "/api/v1/calificaciones/",
  "timestamp": "2026-12-01T20:00:00Z",
  "diagnostico": {"suma_obtenida": "1.05000000", ...},
  "campo": "factor_08"            (cuando aplica)
}
"""
from django.db import DatabaseError, IntegrityError, OperationalError
from django.http import Http404
from django.utils import timezone
from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler

from .calculo import ErrorNegocio

TITULOS = {
    400: "Solicitud inválida",
    401: "No autenticado",
    403: "Operación no permitida",
    404: "No encontrado",
    405: "Método no permitido",
    409: "Conflicto",
    413: "Archivo demasiado grande",
    422: "Regla de negocio incumplida",
    429: "Demasiadas solicitudes",
    503: "Servicio no disponible",
}


def problema(request, estado, codigo, detalle, diagnostico=None, campo=None, headers=None):
    cuerpo = {
        "type": "about:blank",
        "codigo": codigo,
        "title": TITULOS.get(estado, "Error"),
        "status": estado,
        "detail": detalle,
        "instance": request.path if request is not None else "",
        "timestamp": timezone.now().strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    if diagnostico:
        cuerpo["diagnostico"] = diagnostico
    if campo:
        cuerpo["campo"] = campo
    resp = Response(cuerpo, status=estado, headers=headers, content_type="application/problem+json")
    return resp


def _mensaje_mysql(exc):
    """Extrae el texto de un SIGNAL de MySQL, p. ej. 'ERR_BOLA_VIOLATION: ...'."""
    args = getattr(exc, "args", ())
    texto = str(args[1]) if len(args) > 1 else str(exc)
    return texto


def manejador_errores(exc, context):
    request = context.get("request")

    if isinstance(exc, ErrorNegocio):
        return problema(request, exc.estado_http, exc.codigo, exc.mensaje, exc.diagnostico, exc.campo)

    if isinstance(exc, (DatabaseError, IntegrityError)):
        texto = _mensaje_mysql(exc)
        if texto.startswith("ERR_"):
            codigo, _, detalle = texto.partition(":")
            return problema(request, 403, codigo, detalle.strip() or texto)
        if isinstance(exc, IntegrityError) and "ck_cal_suma_8_19" in texto:
            return problema(request, 422, "ERR_SUM_EXCEEDED", "La suma de los factores 8 al 19 supera 1.")
        if isinstance(exc, IntegrityError) and "Duplicate" in texto:
            return problema(request, 409, "ERR_DUPLICATE_KEY", "Ya existe un registro con esa clave.")
        if isinstance(exc, OperationalError) and ("Lock wait timeout" in texto or "Deadlock" in texto):
            return problema(request, 503, "ERR_DATABASE_TIMEOUT",
                            "La base de datos está ocupada. Espere un minuto y reintente.")
        raise exc

    if isinstance(exc, Http404):
        return problema(request, 404, "ERR_NOT_FOUND", "El recurso no existe.")

    respuesta = exception_handler(exc, context)
    if respuesta is None:
        return None

    estado = respuesta.status_code
    if isinstance(exc, exceptions.NotAuthenticated):
        codigo = "ERR_NOT_AUTHENTICATED"
    elif isinstance(exc, exceptions.AuthenticationFailed):
        codigo = "ERR_AUTH_EXPIRED_TOKEN" if "expired" in str(exc.detail).lower() or "token" in str(exc.detail).lower() else "ERR_AUTH_FAILED"
    elif isinstance(exc, exceptions.PermissionDenied):
        codigo = "ERR_FORBIDDEN_OPERATION"
    elif isinstance(exc, exceptions.MethodNotAllowed):
        codigo = "ERR_METHOD_NOT_ALLOWED"
    elif isinstance(exc, exceptions.Throttled):
        codigo = "ERR_TOO_MANY_REQUESTS"
    elif isinstance(exc, exceptions.ValidationError):
        codigo = "ERR_VALIDATION"
    elif estado == status.HTTP_413_REQUEST_ENTITY_TOO_LARGE:
        codigo = "ERR_FILE_TOO_LARGE"
    else:
        codigo = "ERR_REQUEST"

    detalle = respuesta.data
    diagnostico = None
    if isinstance(detalle, dict) and "detail" in detalle:
        detalle = str(detalle["detail"])
    elif isinstance(detalle, (dict, list)):
        diagnostico = {"errores": detalle}
        detalle = "Hay datos inválidos. Revise los campos indicados."
    return problema(request, estado, codigo, str(detalle), diagnostico,
                    headers={k: v for k, v in respuesta.items() if k.lower() in ("retry-after", "allow", "www-authenticate")})
