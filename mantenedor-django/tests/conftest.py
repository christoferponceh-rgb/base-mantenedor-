"""Datos base para las pruebas: Bolsa, dos corredoras, un usuario por rol, mercado e instrumentos."""
from datetime import date

import pytest
from rest_framework.test import APIClient

from apps.catalogo.models import Instrumento, Mercado
from apps.cuentas.models import Institucion, Usuario


@pytest.fixture
def base(db):
    bolsa = Institucion.objects.create(id_institucion="BOLSA", tipo_institucion="BOLSA", nombre="Bolsa")
    cor_a = Institucion.objects.create(id_institucion="COR_A", tipo_institucion="CORREDORA", nombre="Corredora A")
    cor_b = Institucion.objects.create(id_institucion="COR_B", tipo_institucion="CORREDORA", nombre="Corredora B")
    acn = Mercado.objects.create(codigo_mercado="ACN", nombre="Acciones")
    for codigo in ("AAA", "BBB", "CCC"):
        Instrumento.objects.create(mercado=acn, codigo_instrumento=codigo, propietario=bolsa)
    usuarios = {
        "admin": Usuario.objects.create_user("admin", password="Clave-segura-1", rol="ADMIN_NUAM", institucion=bolsa),
        "a": Usuario.objects.create_user("corredor_a", password="Clave-segura-1", rol="CORREDOR", institucion=cor_a),
        "b": Usuario.objects.create_user("corredor_b", password="Clave-segura-1", rol="CORREDOR", institucion=cor_b),
        "auditor": Usuario.objects.create_user("auditor", password="Clave-segura-1", rol="AUDITOR", institucion=bolsa),
    }
    return {"bolsa": bolsa, "cor_a": cor_a, "cor_b": cor_b, "usuarios": usuarios}


@pytest.fixture
def cliente(base):
    """cliente('a') devuelve un APIClient autenticado como ese usuario."""
    def _cliente(nombre):
        c = APIClient()
        c.force_authenticate(base["usuarios"][nombre])
        return c
    return _cliente


def cuerpo(instrumento="AAA", secuencia=1, **extra):
    datos = {
        "ejercicio": 2026, "mercado": "ACN", "instrumento": instrumento, "secuencia_evento": secuencia,
        "fecha_pago": date(2026, 5, 15).isoformat(), "modo": "FACTORES",
        "factores": {"factor_08": "0.50000000", "factor_09": "0.30000000"},
    }
    datos.update(extra)
    return datos
