"""Pruebas de la carga masiva CSV."""
import io

from django.core.files.uploadedfile import SimpleUploadedFile

from apps.auditoria.models import EventoAuditoria
from apps.calificaciones.models import Calificacion
from apps.cargas.lectores import COLUMNAS

URL = "/api/v1/cargas/"


def csv_factores(filas):
    salida = io.StringIO()
    salida.write(",".join(COLUMNAS["FACTORES"]) + "\n")
    for f in filas:
        salida.write(",".join(f) + "\n")
    return salida.getvalue().encode("utf-8")


def fila(instr="AAA", sec="1", f8="0.50000000", f9="0.30000000", desc="Dividendo"):
    return ["2026", "ACN", instr, "2026-05-15", sec, desc, "0", "A", f8, f9] + ["0"] * 28


def subir(c, contenido, modalidad="FACTORES", nombre="carga.csv"):
    return c.post(URL, {"archivo": SimpleUploadedFile(nombre, contenido, content_type="text/csv"),
                        "modalidad": modalidad}, format="multipart")


def test_cp_fun_05_upsert_idempotente(cliente):
    c = cliente("admin")
    # 2 calificaciones ya existen; el archivo trae esas 2 + 8 nuevas.
    contenido_inicial = csv_factores([fila("AAA", "1"), fila("AAA", "2")])
    lote = subir(c, contenido_inicial).data["id_lote"]
    c.post(f"{URL}{lote}/confirmar/")

    filas = [fila("AAA", str(s)) for s in range(1, 11)]
    r = subir(c, csv_factores(filas))
    assert r.status_code == 201
    assert (r.data["nuevos"], r.data["actualizados"], r.data["rechazados"]) == (8, 2, 0)
    f = c.post(f"{URL}{r.data['id_lote']}/confirmar/").data
    assert (f["insertadas"], f["actualizadas"]) == (8, 2)

    # Mismo archivo otra vez: 0 nuevas, 10 actualizadas, sin errores de clave duplicada.
    r = subir(c, csv_factores(filas))
    f = c.post(f"{URL}{r.data['id_lote']}/confirmar/").data
    assert (f["insertadas"], f["actualizadas"], f["rechazadas"]) == (0, 10, 0)
    assert Calificacion.objects.count() == 10
    assert EventoAuditoria.objects.filter(id_lote=f["id_lote"], metodo="CARGA").count() == 10


def test_rechaza_solo_filas_con_error(cliente):
    c = cliente("admin")
    filas = [
        fila("AAA", "1"),
        fila("AAA", "2", f8="0.9", f9="0.2"),          # suma 1.1 -> ERR_SUM_EXCEEDED
        fila("AAA", "3", f8="abc"),                    # texto -> ERR_CSV_DATA_CORRUPTION
        fila("NOEXISTE", "4"),                         # admin: instrumento inexistente
        fila("AAA", "1"),                              # clave repetida en el archivo
        fila("BBB", "5", desc="=HYPERLINK(1)"),        # inyección CSV
        fila("CCC", "6"),
    ]
    r = subir(c, csv_factores(filas))
    assert r.status_code == 201
    assert r.data["rechazados"] == 5
    codigos = {x["fila"]: x["codigo"] for x in r.data["rechazos"]}
    assert codigos == {3: "ERR_SUM_EXCEEDED", 4: "ERR_CSV_DATA_CORRUPTION", 5: "ERR_UNKNOWN_INSTRUMENT",
                       6: "ERR_DUPLICATE_IN_FILE", 7: "ERR_CSV_INJECTION"}
    f = c.post(f"{URL}{r.data['id_lote']}/confirmar/").data
    assert f["insertadas"] == 2
    assert Calificacion.objects.count() == 2


def test_corredor_carga_datos_privados_y_no_inscritos(cliente):
    c = cliente("a")
    r = subir(c, csv_factores([fila("AAA", "1"), fila("PRIVX", "10500"), fila("PRIVY", "50")]))
    assert r.data["rechazados"] == 1
    assert r.data["rechazos"][0]["codigo"] == "ERR_INVALID_SEQUENCE"
    c.post(f"{URL}{r.data['id_lote']}/confirmar/")
    assert set(Calificacion.objects.values_list("propietario_id", flat=True)) == {"COR_A"}
    # La corredora B no ve nada de esto.
    assert cliente("b").get("/api/v1/calificaciones/").data["count"] == 0


def test_modalidad_montos(cliente):
    c = cliente("admin")
    cols = COLUMNAS["MONTOS"]
    valores = ["2026", "ACN", "AAA", "2026-05-15", "1", "", "", ""] + ["1"] + ["3"] + ["0"] * 28
    contenido = (",".join(cols) + "\n" + ",".join(valores) + "\n").encode()
    r = subir(c, contenido, modalidad="MONTOS")
    assert r.status_code == 201, r.data
    assert r.data["vista_previa"][0]["factores"]["factor_09"] == "0.75000000"


def test_estructura_invalida(cliente):
    r = subir(cliente("admin"), b"ejercicio;mercado\n2026;ACN\n")
    assert r.status_code == 400
    assert r.data["codigo"] == "ERR_INVALID_CSV_STRUCTURE"


def test_archivo_muy_grande(cliente, settings):
    settings.TAMANO_MAXIMO_CARGA = 100
    r = subir(cliente("admin"), csv_factores([fila()] * 5))
    assert r.status_code == 413


def test_auditor_no_carga(cliente):
    assert subir(cliente("auditor"), csv_factores([fila()])).status_code == 403


def test_no_se_confirma_lote_ajeno(cliente):
    r = subir(cliente("a"), csv_factores([fila()]))
    assert cliente("b").post(f"{URL}{r.data['id_lote']}/confirmar/").status_code == 404


def test_plantilla(cliente):
    r = cliente("a").get(URL + "plantilla/", {"modalidad": "FACTORES"})
    assert r.status_code == 200
    encabezado = r.content.decode().splitlines()[0].split(",")
    assert len(encabezado) == 38
