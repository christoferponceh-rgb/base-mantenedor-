"""Pruebas de la API de calificaciones: reglas, aislamiento, precedencia y permisos."""
import pytest

from apps.calificaciones.models import Calificacion, CalificacionHistorial

from .conftest import cuerpo

URL = "/api/v1/calificaciones/"


def test_alta_por_montos_calcula_factores(cliente):
    r = cliente("admin").post(URL, cuerpo(modo="MONTOS", factores={},
                                           montos={"monto_08": "100750000", "monto_09": "50250000",
                                                   "monto_11": "41770580"}), format="json")
    assert r.status_code == 201, r.data
    assert r.data["factores"]["factor_08"] == "0.52264199"
    assert r.data["propietario"] == "BOLSA"
    assert r.data["origen"] == "Bolsa"
    assert r.data["montos"]["monto_08"] == "100750000.0000"


def test_calcular_no_guarda(cliente):
    r = cliente("a").post(URL + "calcular/", {"montos": {"monto_08": "1", "monto_09": "3"}}, format="json")
    assert r.status_code == 200
    assert r.data["factores"]["factor_09"] == "0.75000000"
    assert Calificacion.objects.count() == 0


def test_cp_fun_02_suma_excedida_422_y_sin_cambios(cliente):
    c = cliente("admin")
    ok = c.post(URL, cuerpo(), format="json")
    assert ok.status_code == 201
    malo = cuerpo(factores={"factor_08": "0.6", "factor_09": "0.25", "factor_11": "0.2"}, version=1)
    r = c.put(f"{URL}{ok.data['id']}/", malo, format="json")
    assert r.status_code == 422
    assert r["Content-Type"].startswith("application/problem+json")
    assert r.data["codigo"] == "ERR_SUM_EXCEEDED"
    assert Calificacion.objects.get(pk=ok.data["id"]).factor_08 == pytest.approx(0.5)


def test_cp_fun_03_secuencia_no_inscrito(cliente):
    c = cliente("a")
    r = c.post(URL, cuerpo("NUEVO1", 5420, instrumento_no_inscrito=True), format="json")
    assert r.status_code == 400
    assert r.data["codigo"] == "ERR_INVALID_SEQUENCE"
    r = c.post(URL, cuerpo("NUEVO1", 10501, instrumento_no_inscrito=True), format="json")
    assert r.status_code == 201
    assert r.data["propietario"] == "COR_A"
    assert r.data["instrumento_inscrito"] is False
    assert r.data["numero_dividendo"] == 0  # dividendo 0 por defecto


def test_cp_fun_04_precedencia_local(cliente):
    cliente("admin").post(URL, cuerpo("BBB", 1), format="json")
    local = cuerpo("BBB", 1, factores={"factor_08": "0.90000000"})
    assert cliente("a").post(URL, local, format="json").status_code == 201

    filas_a = cliente("a").get(URL, {"instrumento": "BBB"}).data["results"]
    assert len(filas_a) == 1
    assert filas_a[0]["propietario"] == "COR_A"
    assert filas_a[0]["factores"]["factor_08"] == "0.90000000"

    filas_b = cliente("b").get(URL, {"instrumento": "BBB"}).data["results"]
    assert len(filas_b) == 1
    assert filas_b[0]["propietario"] == "BOLSA"

    # Al dar de baja el ajuste local, la corredora A vuelve a ver el dato de la Bolsa.
    assert cliente("a").delete(f"{URL}{filas_a[0]['id']}/").status_code == 204
    filas_a = cliente("a").get(URL, {"instrumento": "BBB"}).data["results"]
    assert filas_a[0]["propietario"] == "BOLSA"
    assert CalificacionHistorial.objects.filter(operacion="BAJA").count() == 1


def test_cp_sec_01_bola(cliente):
    r = cliente("b").post(URL, cuerpo("PRIV", 20000, instrumento_no_inscrito=True), format="json")
    pk = r.data["id"]
    for metodo in ("get", "put", "delete"):
        resp = getattr(cliente("a"), metodo)(f"{URL}{pk}/", cuerpo(), format="json")
        assert resp.status_code == 403, metodo
        assert resp.data["codigo"] == "ERR_BOLA_VIOLATION"
    # Y no aparece en sus listados
    assert cliente("a").get(URL).data["count"] == 0


def test_corredor_no_modifica_dato_de_bolsa(cliente):
    pk = cliente("admin").post(URL, cuerpo(), format="json").data["id"]
    r = cliente("a").put(f"{URL}{pk}/", cuerpo(version=1), format="json")
    assert r.status_code == 403
    assert r.data["codigo"] == "ERR_FORBIDDEN_OPERATION"
    assert cliente("a").delete(f"{URL}{pk}/").status_code == 403


def test_cp_sec_03_asignacion_masiva_ignorada(cliente):
    r = cliente("a").post(URL, cuerpo(propietario="BOLSA", origen="Bolsa"), format="json")
    assert r.status_code == 201
    assert r.data["propietario"] == "COR_A"


def test_auditor_no_escribe(cliente):
    r = cliente("auditor").post(URL, cuerpo(), format="json")
    assert r.status_code == 403
    assert cliente("auditor").get(URL).status_code == 200


def test_clave_duplicada_409(cliente):
    c = cliente("admin")
    assert c.post(URL, cuerpo(), format="json").status_code == 201
    r = c.post(URL, cuerpo(), format="json")
    assert r.status_code == 409
    assert r.data["codigo"] == "ERR_DUPLICATE_KEY"


def test_misma_clave_distinto_dueno_no_es_duplicado(cliente):
    assert cliente("admin").post(URL, cuerpo(), format="json").status_code == 201
    assert cliente("a").post(URL, cuerpo(), format="json").status_code == 201
    assert cliente("b").post(URL, cuerpo(), format="json").status_code == 201


def test_bloqueo_optimista(cliente):
    c = cliente("admin")
    pk = c.post(URL, cuerpo(), format="json").data["id"]
    assert c.put(f"{URL}{pk}/", cuerpo(version=1, descripcion="v2"), format="json").status_code == 200
    r = c.put(f"{URL}{pk}/", cuerpo(version=1, descripcion="v3"), format="json")
    assert r.status_code == 409
    assert r.data["codigo"] == "ERR_CONCURRENT_UPDATE"
    assert CalificacionHistorial.objects.filter(operacion="MODIFICACION").count() == 1


def test_pasar_de_montos_a_factores_borra_montos(cliente):
    c = cliente("admin")
    r = c.post(URL, cuerpo(modo="MONTOS", montos={"monto_08": "10"}), format="json")
    assert r.data["montos"] is not None
    r = c.put(f"{URL}{r.data['id']}/", cuerpo(version=1), format="json")
    assert r.status_code == 200
    assert r.data["montos"] is None


def test_sin_token_401(db):
    from rest_framework.test import APIClient
    r = APIClient().get(URL)
    assert r.status_code == 401
