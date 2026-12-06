"""
Lógica de negocio de las calificaciones (la "capa de lógica" de la vista de
desarrollo). Las vistas de la API y la carga masiva llaman a estas funciones;
nunca escriben en las tablas por su cuenta.

Funciones principales:
- calificaciones_visibles(usuario): qué filas puede ver cada rol, aplicando el
  aislamiento por corredora y la precedencia del dato local.
- obtener_para_lectura / verificar_escritura: controles por registro (BOLA).
- guardar_calificacion: crea o actualiza (upsert) una calificación, con o sin
  montos, validando todas las reglas.
- eliminar_calificacion: baja de un registro, dejando copia en el historial.
"""
import logging
from dataclasses import dataclass
from datetime import date

from django.conf import settings
from django.db.models import Exists, OuterRef, Q
from django.forms.models import model_to_dict

from apps.catalogo.models import Instrumento, Mercado
from apps.cuentas.models import Institucion, Usuario

from .calculo import ErrorNegocio, a_decimal, calcular_factores, validar_factores
from .models import CAMPOS_FACTOR, CAMPOS_MONTO, Calificacion, CalificacionHistorial, CalificacionMonto

log_seguridad = logging.getLogger("seguridad")

MODO_MONTOS = "MONTOS"
MODO_FACTORES = "FACTORES"


# ---------------------------------------------------------------------------
# Lectura: aislamiento y precedencia
# ---------------------------------------------------------------------------
def calificaciones_visibles(usuario: Usuario):
    """
    - Corredor: sus filas + filas de la Bolsa. Si su corredora tiene una fila
      para el mismo evento (ejercicio, mercado, instrumento, secuencia), se
      muestra la suya y se oculta la de la Bolsa (precedencia local, solo al leer).
    - Administrador NUAM y auditor: todas las filas (solo lectura para el auditor).
    """
    base = Calificacion.objects.select_related("propietario", "mercado", "instrumento", "modificado_por")
    if usuario.es_corredor:
        propia = Calificacion.objects.filter(
            propietario_id=usuario.institucion_id,
            ejercicio=OuterRef("ejercicio"),
            mercado_id=OuterRef("mercado_id"),
            instrumento_id=OuterRef("instrumento_id"),
            secuencia_evento=OuterRef("secuencia_evento"),
        )
        return base.filter(
            Q(propietario_id=usuario.institucion_id)
            | (Q(propietario__tipo_institucion=Institucion.BOLSA) & ~Exists(propia))
        )
    if usuario.es_admin_nuam or usuario.es_auditor:
        return base
    return base.none()


def obtener_para_lectura(usuario: Usuario, pk) -> Calificacion:
    """Devuelve una calificación si el usuario puede verla; si no, 404 o 403."""
    try:
        cal = Calificacion.objects.select_related("propietario", "mercado", "instrumento").get(pk=pk)
    except Calificacion.DoesNotExist:
        raise ErrorNegocio("ERR_NOT_FOUND", "La calificación no existe.", 404)
    if usuario.es_corredor and not (
        cal.propietario_id == usuario.institucion_id or cal.propietario.es_bolsa
    ):
        _alerta_bola(usuario, cal)
    return cal


def verificar_escritura(usuario: Usuario, propietario_id: str):
    """Solo se escribe sobre datos de la propia institución. El auditor nunca escribe."""
    if usuario.es_auditor:
        raise ErrorNegocio("ERR_FORBIDDEN_OPERATION", "El auditor solo puede consultar.", 403)
    if usuario.institucion_id is None:
        raise ErrorNegocio("ERR_FORBIDDEN_OPERATION", "El usuario no tiene institución asignada.", 403)
    if usuario.es_admin_nuam and not usuario.institucion.es_bolsa:
        raise ErrorNegocio("ERR_FORBIDDEN_OPERATION", "El administrador NUAM debe pertenecer a la Bolsa.", 403)
    if propietario_id != usuario.institucion_id:
        if usuario.es_admin_nuam:
            raise ErrorNegocio(
                "ERR_FORBIDDEN_OPERATION",
                "El administrador NUAM gestiona solo los datos centrales de la Bolsa.", 403,
            )
        raise ErrorNegocio(
            "ERR_FORBIDDEN_OPERATION",
            "No puede modificar datos centrales de la Bolsa ni de otra corredora. "
            "Para ajustar un dato de la Bolsa, cree su propia versión.", 403,
        )


def _alerta_bola(usuario, cal):
    log_seguridad.warning(
        "BOLA: usuario %s (%s) intentó acceder a la calificación %s de %s",
        usuario.username, usuario.institucion_id, cal.pk, cal.propietario_id,
    )
    raise ErrorNegocio(
        "ERR_BOLA_VIOLATION", "No tiene permiso para acceder a este registro.", 403
    )


# ---------------------------------------------------------------------------
# Instrumentos
# ---------------------------------------------------------------------------
def resolver_instrumento(usuario, codigo_mercado, codigo_instrumento, crear_no_inscrito=False, descripcion=""):
    """
    Busca el instrumento que corresponde al usuario:
    1. uno propio de su institución (no inscrito, si es corredora);
    2. si no, el de la Bolsa (inscrito).
    Si no existe y crear_no_inscrito=True, una corredora lo crea como no inscrito.
    """
    try:
        mercado = Mercado.objects.get(pk=str(codigo_mercado).strip().upper(), activo=True)
    except Mercado.DoesNotExist:
        raise ErrorNegocio("ERR_UNKNOWN_MARKET", f"El mercado '{codigo_mercado}' no existe.", 422, campo="mercado")

    codigo = str(codigo_instrumento or "").strip().upper()
    if not codigo:
        raise ErrorNegocio("ERR_REQUIRED_FIELD", "El instrumento es obligatorio.", 400, campo="instrumento")

    candidatos = Instrumento.objects.filter(mercado=mercado, codigo_instrumento=codigo, activo=True)
    propio = candidatos.filter(propietario_id=usuario.institucion_id).first()
    if propio:
        return propio
    de_bolsa = candidatos.filter(propietario__tipo_institucion=Institucion.BOLSA).first()
    if de_bolsa:
        return de_bolsa

    # Corredora: crea un instrumento NO inscrito (dueño = la corredora).
    # Administrador NUAM: crea un instrumento inscrito (dueño = la Bolsa).
    if crear_no_inscrito and (usuario.es_corredor or usuario.es_admin_nuam):
        return Instrumento.objects.create(
            mercado=mercado, codigo_instrumento=codigo, propietario_id=usuario.institucion_id,
            descripcion=descripcion or "",
        )
    raise ErrorNegocio(
        "ERR_UNKNOWN_INSTRUMENT",
        f"El instrumento '{codigo}' no existe en el mercado {mercado.pk}. "
        "Si no está inscrito en la Bolsa, márquelo como instrumento no inscrito.",
        422, campo="instrumento",
    )


# ---------------------------------------------------------------------------
# Escritura
# ---------------------------------------------------------------------------
@dataclass
class DatosCalificacion:
    """Datos ya leídos (desde el formulario o desde una fila del CSV)."""

    ejercicio: int
    mercado: str
    instrumento: str
    secuencia_evento: int
    fecha_pago: date
    modo: str  # MONTOS o FACTORES
    descripcion: str = ""
    numero_dividendo: int = 0
    tipo_sociedad: str = ""
    montos: dict = None
    factores: dict = None
    instrumento_no_inscrito: bool = False
    descripcion_instrumento: str = ""


def preparar(usuario, datos: DatosCalificacion):
    """
    Valida los datos y calcula los factores SIN guardar nada.
    Devuelve (instrumento, factores, montos_o_None, avisos).
    Se usa en la vista previa y antes de guardar.
    """
    if not (2000 <= int(datos.ejercicio) <= 2100):
        raise ErrorNegocio("ERR_INVALID_YEAR", "El ejercicio debe estar entre 2000 y 2100.", 400, campo="ejercicio")
    if int(datos.secuencia_evento) <= 0:
        raise ErrorNegocio("ERR_INVALID_SEQUENCE", "La secuencia de evento debe ser mayor que 0.", 400,
                           campo="secuencia_evento")
    if datos.tipo_sociedad not in ("", "A", "C"):
        raise ErrorNegocio("ERR_INVALID_FIELD", "El tipo de sociedad debe ser A (abierta) o C (cerrada).", 400,
                           campo="tipo_sociedad")

    instrumento = resolver_instrumento(
        usuario, datos.mercado, datos.instrumento,
        crear_no_inscrito=False, descripcion=datos.descripcion_instrumento,
    ) if not datos.instrumento_no_inscrito else None

    # Regla HU-02: instrumentos no inscritos usan secuencia > 10.000.
    # Para el administrador NUAM, marcar "nuevo instrumento" crea uno inscrito (de la Bolsa).
    no_inscrito = (datos.instrumento_no_inscrito and usuario.es_corredor) or (
        instrumento is not None and not instrumento.inscrito)
    minimo = settings.MANTENEDOR["SECUENCIA_MINIMA_NO_INSCRITO"]
    if no_inscrito and int(datos.secuencia_evento) <= minimo:
        raise ErrorNegocio(
            "ERR_INVALID_SEQUENCE",
            f"Para un instrumento no inscrito la secuencia de evento debe ser mayor que {minimo:,}".replace(",", ".")
            + ". El rango 1 a 10.000 está reservado para la Bolsa.",
            400, campo="secuencia_evento",
        )

    avisos = []
    montos = None
    if datos.modo == MODO_MONTOS:
        montos = {c: a_decimal((datos.montos or {}).get(c), c) for c in CAMPOS_MONTO}
        resultado = calcular_factores(montos)
        factores = resultado.factores
        avisos = resultado.avisos
    elif datos.modo == MODO_FACTORES:
        factores = dict(datos.factores or {})
    else:
        raise ErrorNegocio("ERR_INVALID_MODE", "La modalidad debe ser MONTOS o FACTORES.", 400, campo="modo")

    validar_factores(factores)  # rangos, 8 decimales y suma 8-19 <= 1
    return instrumento, factores, montos, avisos


def guardar_calificacion(usuario, datos: DatosCalificacion, metodo, id_lote=None,
                         instancia=None, version_esperada=None, solo_crear=False):
    """
    Crea o actualiza una calificación. Debe llamarse dentro de contexto_bd().

    - instancia: calificación a modificar (edición desde la pantalla).
    - solo_crear: True en un alta manual: si la clave ya existe → ERR_DUPLICATE_KEY.
    - En la carga masiva (instancia=None, solo_crear=False) se hace upsert por la
      clave de 5 campos (HU-08).

    Devuelve (calificacion, creada: bool, avisos).
    """
    propietario_id = usuario.institucion_id
    verificar_escritura(usuario, propietario_id)

    instrumento, factores, montos, avisos = preparar(usuario, datos)
    if instrumento is None:  # alta de instrumento no inscrito (HU-02)
        instrumento = resolver_instrumento(
            usuario, datos.mercado, datos.instrumento, crear_no_inscrito=True,
            descripcion=datos.descripcion_instrumento,
        )
        if instrumento.inscrito and usuario.es_corredor:
            raise ErrorNegocio(
                "ERR_INSTRUMENT_REGISTERED",
                "Ese instrumento ya está inscrito en la Bolsa: no lo marque como no inscrito.", 422,
                campo="instrumento",
            )

    clave = dict(
        propietario_id=propietario_id, ejercicio=int(datos.ejercicio), mercado_id=instrumento.mercado_id,
        instrumento=instrumento, secuencia_evento=int(datos.secuencia_evento),
    )

    if instancia is not None:
        verificar_escritura(usuario, instancia.propietario_id)
        cal = Calificacion.objects.select_for_update().get(pk=instancia.pk)
        if version_esperada is not None and int(version_esperada) != cal.version:
            raise ErrorNegocio(
                "ERR_CONCURRENT_UPDATE",
                "Otra persona modificó esta calificación mientras usted la editaba. Recargue y vuelva a intentar.",
                409,
            )
        otra = Calificacion.objects.filter(**clave).exclude(pk=cal.pk).exists()
        if otra:
            raise ErrorNegocio("ERR_DUPLICATE_KEY", "Ya existe otra calificación con esa clave.", 409)
    else:
        cal = Calificacion.objects.select_for_update().filter(**clave).first()
        if cal is not None and solo_crear:
            raise ErrorNegocio(
                "ERR_DUPLICATE_KEY",
                "Ya existe una calificación suya con el mismo ejercicio, mercado, instrumento y secuencia. "
                "Modifique la existente en lugar de crear un duplicado.", 409,
            )

    creada = cal is None
    if creada:
        cal = Calificacion(**clave, creado_por=usuario)
    else:
        _archivar(cal, CalificacionHistorial.MODIFICACION, usuario)
        for campo, valor in clave.items():
            setattr(cal, campo, valor)
        cal.version += 1

    cal.fecha_pago = datos.fecha_pago
    cal.descripcion = datos.descripcion or ""
    cal.numero_dividendo = int(datos.numero_dividendo or 0)
    cal.tipo_sociedad = datos.tipo_sociedad or ""
    cal.metodo_actualizacion = metodo
    cal.id_lote = id_lote
    cal.modificado_por = usuario
    for campo in CAMPOS_FACTOR:
        setattr(cal, campo, factores[campo])
    cal.save()

    # Montos: se guardan si vinieron; si ahora se ingresó por factores, se borran
    # los montos anteriores para que no queden montos que no calzan con los factores.
    existente = CalificacionMonto.objects.filter(calificacion=cal).first()
    if montos is not None:
        fila = existente or CalificacionMonto(calificacion=cal)
        for campo in CAMPOS_MONTO:
            setattr(fila, campo, montos[campo])
        fila.save()
    elif existente is not None:
        existente.delete()

    return cal, creada, avisos


def eliminar_calificacion(usuario, cal: Calificacion):
    """Baja de una calificación (HU-05). Debe llamarse dentro de contexto_bd()."""
    verificar_escritura(usuario, cal.propietario_id)
    cal = Calificacion.objects.select_for_update().get(pk=cal.pk)
    _archivar(cal, CalificacionHistorial.BAJA, usuario)
    cal.delete()  # también borra sus montos; los triggers registran ambos eventos


def _archivar(cal: Calificacion, operacion, usuario):
    """Copia la versión vigente al historial antes de cambiarla o borrarla (RF-07)."""
    datos = model_to_dict(cal)
    datos = {k: (str(v) if v is not None else None) for k, v in datos.items()}
    montos = CalificacionMonto.objects.filter(calificacion=cal).first()
    if montos:
        datos["montos"] = {c: (str(v) if v is not None else None) for c, v in montos.montos().items()}
    CalificacionHistorial.objects.create(
        id_propietario_dato=cal.propietario_id,
        ejercicio=cal.ejercicio,
        codigo_mercado=cal.mercado_id,
        codigo_instrumento=cal.instrumento.codigo_instrumento,
        secuencia_evento=cal.secuencia_evento,
        version=cal.version,
        operacion=operacion,
        vigente_desde=cal.modificado_en,
        cambiado_por=usuario.username,
        datos=datos,
    )
