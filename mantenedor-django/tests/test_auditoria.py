"""Pruebas de la auditoría inmutable, su visibilidad y la autenticación."""
import pytest
from django.db import DatabaseError, connection, transaction
from rest_framework.test import APIClient

from apps.auditoria.contexto import contexto_bd
from apps.auditoria.models import ConsultaAuditoria, EventoAuditoria
from apps.auditoria.verificacion import verificar_cadena
from apps.calificaciones.models import Calificacion

from .conftest import cuerpo

CAL = "/api/v1/calificaciones/"
EVT = "/api/v1/auditoria/eventos/"


def test_cada_cambio_genera_evento(cliente):
    c = cliente("admin")
    pk = c.post(CAL, cuerpo(), format="json").data["id"]
    c.put(f"{CAL}{pk}/", cuerpo(version=1, descripcion="cambio"), format="json")
    c.delete(f"{CAL}{pk}/")
    ops = list(EventoAuditoria.objects.filter(tabla="calificacion").order_by("id_evento")
               .values_list("operacion", "usuario", "metodo", "rol"))
    assert ops == [("ALTA", "admin", "MANUAL", "ADMIN_NUAM"), ("MODIFICACION", "admin", "MANUAL", "ADMIN_NUAM"),
                   ("BAJA", "admin", "MANUAL", "ADMIN_NUAM")]
    assert verificar_cadena()["integra"] is True


def test_cp_int_01_api_solo_lectura(cliente):
    cliente("admin").post(CAL, cuerpo(), format="json")
    evt = EventoAuditoria.objects.first().pk
    c = cliente("auditor")
    assert c.put(f"{EVT}{evt}/", {}, format="json").status_code == 405
    assert c.patch(f"{EVT}{evt}/", {}, format="json").status_code == 405
    assert c.delete(f"{EVT}{evt}/").status_code == 405


def test_cp_int_01_base_de_datos_rechaza_update_y_delete(cliente):
    cliente("admin").post(CAL, cuerpo(), format="json")
    for sql in ("UPDATE auditoria_evento SET usuario = 'x'", "DELETE FROM auditoria_evento"):
        with pytest.raises(DatabaseError) as e:
            with transaction.atomic(), connection.cursor() as cur:
                cur.execute(sql)
        assert "ERR_AUDITORIA_INMUTABLE" in str(e.value)


def test_verificacion_detecta_evento_falso(cliente):
    cliente("admin").post(CAL, cuerpo(), format="json")
    ultimo = EventoAuditoria.objects.order_by("-id_evento").first()
    # Alguien inserta un evento "a mano" sin pasar por el procedimiento: hash inventado.
    with connection.cursor() as cur:
        cur.execute(
            "INSERT INTO auditoria_evento (id_evento, ocurrido_en, usuario, rol, id_institucion_usuario, metodo,"
            " tabla, operacion, id_propietario_dato, clave_registro, codigo_instrumento, valores_antes,"
            " valores_despues, hash_anterior, hash_evento) VALUES (%s, UTC_TIMESTAMP(6), 'intruso', '', '',"
            " 'SQL', 'calificacion', 'BAJA', 'BOLSA', 'x', '', '', '', %s, %s)",
            [ultimo.id_evento + 1, ultimo.hash_evento, "f" * 64])
    r = verificar_cadena()
    assert r["integra"] is False


def test_trigger_respaldo_aislamiento(base):
    """Aunque la aplicación tuviera un error, MySQL rechaza escribir con dueño ajeno."""
    from apps.catalogo.models import Instrumento
    u = base["usuarios"]["a"]
    with pytest.raises(DatabaseError) as e:
        with contexto_bd(u):
            Calificacion.objects.create(
                propietario_id="BOLSA", ejercicio=2026, mercado_id="ACN",
                instrumento=Instrumento.objects.get(codigo_instrumento="AAA"), secuencia_evento=1,
                fecha_pago="2026-01-01", creado_por=u, modificado_por=u)
    assert "ERR_BOLA_VIOLATION" in str(e.value)


def test_consulta_del_auditor_queda_registrada(cliente):
    cliente("admin").post(CAL, cuerpo(), format="json")
    r = cliente("auditor").get(EVT, {"instrumento": "AAA"})
    assert r.status_code == 200
    consulta = ConsultaAuditoria.objects.get()
    assert consulta.usuario == "auditor"
    assert "AAA" in consulta.filtros
    # El administrador NUAM ve esa consulta (testigo); el corredor no.
    assert cliente("admin").get("/api/v1/auditoria/consultas/").data["count"] == 1
    assert cliente("a").get("/api/v1/auditoria/consultas/").status_code == 403
    # Las consultas del administrador no se registran como consultas de auditor.
    cliente("admin").get(EVT)
    assert ConsultaAuditoria.objects.count() == 1


def test_corredor_ve_solo_bolsa_y_su_corredora(cliente):
    cliente("admin").post(CAL, cuerpo("AAA", 1), format="json")
    cliente("a").post(CAL, cuerpo("BBB", 1), format="json")
    cliente("b").post(CAL, cuerpo("CCC", 1), format="json")
    duenos = {e["id_propietario_dato"] for e in cliente("a").get(EVT).data["results"]}
    assert duenos == {"BOLSA", "COR_A"}
    duenos = {e["id_propietario_dato"] for e in cliente("auditor").get(EVT).data["results"]}
    assert duenos == {"BOLSA", "COR_A", "COR_B"}


def test_visibilidad_configurable(cliente, settings):
    settings.MANTENEDOR = {**settings.MANTENEDOR, "ADMIN_VE_BITACORA": False, "CORREDOR_VE_BITACORA": False}
    assert cliente("admin").get(EVT).status_code == 403
    assert cliente("a").get(EVT).status_code == 403
    assert cliente("auditor").get(EVT).status_code == 200


def test_exportar_csv(cliente):
    cliente("admin").post(CAL, cuerpo(), format="json")
    r = cliente("auditor").get(EVT, {"formato": "csv"})
    assert r.status_code == 200
    assert "id_evento" in r.content.decode("utf-8-sig").splitlines()[0]


def test_login_jwt_y_bloqueo(base):
    c = APIClient()
    r = c.post("/api/v1/auth/login/", {"username": "corredor_a", "password": "Clave-segura-1"}, format="json")
    assert r.status_code == 200
    assert r.data["usuario"]["rol"] == "CORREDOR"
    token = r.data["access"]
    c.credentials(HTTP_AUTHORIZATION="Bearer " + token)
    assert c.get(CAL).status_code == 200

    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION="Bearer " + token[:-3] + "abc")  # firma alterada
    assert c.get(CAL).status_code == 401

    c = APIClient()
    for _ in range(5):
        assert c.post("/api/v1/auth/login/", {"username": "corredor_b", "password": "mala"}, format="json").status_code == 401
    r = c.post("/api/v1/auth/login/", {"username": "corredor_b", "password": "Clave-segura-1"}, format="json")
    assert r.status_code == 403
    assert r.data["codigo"] == "ERR_ACCOUNT_LOCKED"
