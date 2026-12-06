"""
Carga masiva en dos pasos (HU-06, HU-07, HU-08):

1. previsualizar(): lee el archivo, valida cada fila con las MISMAS reglas del
   ingreso manual, calcula factores si vienen montos y cuenta cuántas filas
   serán nuevas, cuántas actualizarán y cuántas se rechazan. No modifica
   ninguna calificación. Deja el lote en estado PREVISUALIZADO.
2. confirmar(): guarda las filas válidas (upsert por la clave de 5 campos).
   Cada fila va en su propio punto de guardado: si una falla, se rechaza solo
   esa fila y las demás se guardan (decisión C-19, confirmada por Nara el
   01-12-2026). Todos los eventos de auditoría quedan asociados al lote.
"""
import hashlib
from datetime import datetime

from django.conf import settings
from django.db import DatabaseError, transaction
from django.utils import timezone

from apps.auditoria.contexto import contexto_bd
from apps.auditoria.models import LoteCarga
from apps.calificaciones.calculo import ErrorNegocio
from apps.calificaciones.models import CAMPOS_FACTOR, CAMPOS_MONTO, Calificacion
from apps.calificaciones.servicios import (DatosCalificacion, guardar_calificacion, preparar,
                                           verificar_escritura)

from .lectores import LECTORES
from .models import CargaRechazo

CARACTERES_PELIGROSOS = ("=", "+", "-", "@", "\t", "\r")
MAX_FILAS_VISTA_PREVIA = 50


def _fecha(texto):
    for formato in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(texto, formato).date()
        except ValueError:
            continue
    raise ErrorNegocio("ERR_INVALID_DATE", f"Fecha de pago inválida: '{texto}'. Use AAAA-MM-DD.", 422)


def _entero(texto, campo, defecto=None):
    if texto in ("", None):
        if defecto is not None:
            return defecto
        raise ErrorNegocio("ERR_REQUIRED_FIELD", f"El campo {campo} es obligatorio.", 422)
    try:
        return int(texto)
    except ValueError:
        raise ErrorNegocio("ERR_CSV_DATA_CORRUPTION", f"El campo {campo} debe ser un número entero ('{texto}').", 422)


def fila_a_datos(fila: dict, modalidad: str) -> DatosCalificacion:
    """Convierte una fila del archivo en DatosCalificacion (sin validar reglas de negocio)."""
    for obligatorio in ("ejercicio", "mercado", "instrumento", "fecha_pago", "secuencia_evento"):
        if not fila.get(obligatorio):
            raise ErrorNegocio("ERR_REQUIRED_FIELD", f"El campo {obligatorio} es obligatorio.", 422)
    descripcion = fila.get("descripcion", "")
    # Prevención de inyección CSV: un texto que empieza con = + - @ podría
    # ejecutarse como fórmula si alguien abre el archivo en Excel.
    if descripcion.startswith(CARACTERES_PELIGROSOS):
        raise ErrorNegocio("ERR_CSV_INJECTION", "La descripción no puede comenzar con = + - @.", 422)
    if len(descripcion) > 50:
        raise ErrorNegocio("ERR_INVALID_FIELD", "La descripción tiene más de 50 caracteres.", 422)
    return DatosCalificacion(
        ejercicio=_entero(fila["ejercicio"], "ejercicio"),
        mercado=fila["mercado"],
        instrumento=fila["instrumento"],
        secuencia_evento=_entero(fila["secuencia_evento"], "secuencia_evento"),
        fecha_pago=_fecha(fila["fecha_pago"]),
        modo=modalidad,
        descripcion=descripcion,
        numero_dividendo=_entero(fila.get("dividendo"), "dividendo", defecto=0),
        tipo_sociedad=(fila.get("tipo_sociedad") or "").upper(),
        montos={c: fila.get(c) for c in CAMPOS_MONTO} if modalidad == "MONTOS" else None,
        factores={c: fila.get(c) for c in CAMPOS_FACTOR} if modalidad == "FACTORES" else None,
    )


def _preparar_fila(usuario, datos: DatosCalificacion):
    """Valida una fila. Si el instrumento no existe y quien carga es una corredora,
    se trata como instrumento no inscrito (exige secuencia > 10.000)."""
    try:
        return preparar(usuario, datos)
    except ErrorNegocio as e:
        if e.codigo == "ERR_UNKNOWN_INSTRUMENT" and usuario.es_corredor:
            datos.instrumento_no_inscrito = True
            return preparar(usuario, datos)
        raise


def _existe(usuario, datos: DatosCalificacion, instrumento):
    if instrumento is None:
        return False
    return Calificacion.objects.filter(
        propietario_id=usuario.institucion_id, ejercicio=datos.ejercicio, mercado_id=instrumento.mercado_id,
        instrumento=instrumento, secuencia_evento=datos.secuencia_evento,
    ).exists()


def previsualizar(usuario, archivo, modalidad: str, formato: str = "CSV"):
    verificar_escritura(usuario, usuario.institucion_id)
    modalidad = (modalidad or "").upper()
    if modalidad not in ("FACTORES", "MONTOS"):
        raise ErrorNegocio("ERR_INVALID_MODE", "La modalidad debe ser FACTORES o MONTOS.", 400)
    if formato not in LECTORES:
        raise ErrorNegocio("ERR_UNSUPPORTED_FORMAT", f"Formato {formato} aún no soportado. Use CSV.", 400)
    if not archivo.name.lower().endswith(".csv"):
        raise ErrorNegocio("ERR_INVALID_CSV_STRUCTURE", "El archivo debe tener extensión .csv.", 400)
    if archivo.size > settings.TAMANO_MAXIMO_CARGA:
        raise ErrorNegocio("ERR_FILE_TOO_LARGE", "El archivo supera el límite de 10 MB.", 413)

    contenido = archivo.read()
    lector = LECTORES[formato]()
    filas = lector.leer(contenido, modalidad)
    if not filas:
        raise ErrorNegocio("ERR_INVALID_CSV_STRUCTURE", "El archivo no tiene filas de datos.", 400)

    rechazos, preparadas, vista = [], [], []
    nuevos = actualizados = 0
    claves_vistas = {}

    for numero, fila in filas:
        if "__error__" in fila:
            rechazos.append((numero, "ERR_INVALID_CSV_STRUCTURE", fila["__error__"]))
            continue
        try:
            datos = fila_a_datos(fila, modalidad)
            instrumento, factores, _, avisos = _preparar_fila(usuario, datos)
        except ErrorNegocio as e:
            rechazos.append((numero, e.codigo, e.mensaje))
            continue

        clave = (datos.ejercicio, datos.mercado.upper(), datos.instrumento.upper(), datos.secuencia_evento)
        if clave in claves_vistas:
            rechazos.append((numero, "ERR_DUPLICATE_IN_FILE",
                             f"La clave ya aparece en la fila {claves_vistas[clave]} del mismo archivo."))
            continue
        claves_vistas[clave] = numero

        existe = _existe(usuario, datos, instrumento)
        if existe:
            actualizados += 1
        else:
            nuevos += 1
        preparadas.append({"fila": numero, "valores": fila})
        if len(vista) < MAX_FILAS_VISTA_PREVIA:
            vista.append({
                "fila": numero, "accion": "ACTUALIZA" if existe else "NUEVO",
                "ejercicio": datos.ejercicio, "mercado": datos.mercado.upper(),
                "instrumento": datos.instrumento.upper(), "secuencia_evento": datos.secuencia_evento,
                "fecha_pago": datos.fecha_pago.isoformat(),
                "no_inscrito": bool(datos.instrumento_no_inscrito or (instrumento and not instrumento.inscrito)),
                "factores": {k: f"{v:.8f}" for k, v in factores.items()},
                "avisos": [a["codigo"] for a in avisos],
            })

    with transaction.atomic():
        lote = LoteCarga.objects.create(
            usuario=usuario.username, id_institucion=usuario.institucion_id, nombre_archivo=archivo.name[:255],
            formato_archivo=lector.formato, version_lector=lector.version, modalidad=modalidad,
            hash_archivo=hashlib.sha256(contenido).hexdigest(), total_filas=len(filas),
            filas_validas=len(preparadas), filas_rechazadas=len(rechazos), filas_preparadas=preparadas,
        )
        CargaRechazo.objects.bulk_create([
            CargaRechazo(id_lote=lote.pk, numero_fila=n, codigo_error=c, detalle=d[:500]) for n, c, d in rechazos
        ])

    return {
        "id_lote": lote.pk, "nombre_archivo": lote.nombre_archivo, "modalidad": modalidad,
        "hash_archivo": lote.hash_archivo, "total_filas": len(filas), "nuevos": nuevos,
        "actualizados": actualizados, "rechazados": len(rechazos), "vista_previa": vista,
        "rechazos": [{"fila": n, "codigo": c, "detalle": d} for n, c, d in rechazos[:200]],
    }


def confirmar(usuario, id_lote: int):
    try:
        lote = LoteCarga.objects.get(pk=id_lote, usuario=usuario.username)
    except LoteCarga.DoesNotExist:
        raise ErrorNegocio("ERR_NOT_FOUND", "El lote no existe o no es suyo.", 404)
    if lote.estado != LoteCarga.PREVISUALIZADO:
        raise ErrorNegocio("ERR_LOTE_CERRADO", f"El lote ya está {lote.get_estado_display().lower()}.", 409)
    verificar_escritura(usuario, lote.id_institucion)

    insertadas = actualizadas = 0
    nuevos_rechazos = []
    with contexto_bd(usuario, metodo=Calificacion.CARGA, id_lote=lote.pk):
        for item in lote.filas_preparadas:
            numero, fila = item["fila"], item["valores"]
            try:
                with transaction.atomic():  # punto de guardado por fila
                    datos = fila_a_datos(fila, lote.modalidad)
                    try:
                        _, creada, _ = guardar_calificacion(usuario, datos, Calificacion.CARGA, id_lote=lote.pk)
                    except ErrorNegocio as e:
                        if e.codigo == "ERR_UNKNOWN_INSTRUMENT" and usuario.es_corredor:
                            datos.instrumento_no_inscrito = True
                            _, creada, _ = guardar_calificacion(usuario, datos, Calificacion.CARGA, id_lote=lote.pk)
                        else:
                            raise
            except ErrorNegocio as e:
                nuevos_rechazos.append((numero, e.codigo, e.mensaje))
                continue
            except DatabaseError as e:
                nuevos_rechazos.append((numero, "ERR_DATABASE", str(e)[:400]))
                continue
            if creada:
                insertadas += 1
            else:
                actualizadas += 1

        CargaRechazo.objects.bulk_create([
            CargaRechazo(id_lote=lote.pk, numero_fila=n, codigo_error=c, detalle=d[:500])
            for n, c, d in nuevos_rechazos
        ])
        lote.estado = LoteCarga.CONFIRMADO
        lote.insertadas = insertadas
        lote.actualizadas = actualizadas
        lote.filas_rechazadas += len(nuevos_rechazos)
        lote.filas_validas = insertadas + actualizadas
        lote.filas_preparadas = []  # ya no se necesitan
        lote.cerrado_en = timezone.now()
        lote.save()

    return resumen_lote(lote)


def descartar(usuario, id_lote: int):
    lote = LoteCarga.objects.filter(pk=id_lote, usuario=usuario.username, estado=LoteCarga.PREVISUALIZADO).first()
    if not lote:
        raise ErrorNegocio("ERR_NOT_FOUND", "No hay un lote pendiente con ese número.", 404)
    lote.estado = LoteCarga.DESCARTADO
    lote.filas_preparadas = []
    lote.cerrado_en = timezone.now()
    lote.save()
    return resumen_lote(lote)


def resumen_lote(lote):
    rechazos = CargaRechazo.objects.filter(id_lote=lote.pk)
    return {
        "id_lote": lote.pk, "nombre_archivo": lote.nombre_archivo, "modalidad": lote.modalidad,
        "estado": lote.estado, "usuario": lote.usuario, "institucion": lote.id_institucion,
        "hash_archivo": lote.hash_archivo, "total_filas": lote.total_filas,
        "insertadas": lote.insertadas, "actualizadas": lote.actualizadas,
        "rechazadas": lote.filas_rechazadas, "creado_en": lote.creado_en, "cerrado_en": lote.cerrado_en,
        "rechazos": [{"fila": r.numero_fila, "codigo": r.codigo_error, "detalle": r.detalle} for r in rechazos[:500]],
    }
