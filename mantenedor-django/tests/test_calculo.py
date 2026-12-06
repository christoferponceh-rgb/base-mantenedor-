"""Pruebas del motor de cálculo (no usan la base de datos)."""
from decimal import Decimal

import pytest

from apps.calificaciones.calculo import ErrorNegocio, calcular_factores, validar_factores


def test_cp_fun_01_calculo_8_decimales():
    """CP-FUN-01. Nota: el informe espera 0.26067255 y 0.21668546, pero el cálculo
    exacto con ROUND_HALF_UP da 0.26067256 y 0.21668545 (0.2606725569... y 0.2166854506...)."""
    r = calcular_factores({"monto_08": "100750000", "monto_09": "50250000", "monto_11": "41770580"})
    assert r.base == Decimal("192770580")
    assert r.factores["factor_08"] == Decimal("0.52264199")
    assert r.factores["factor_09"] == Decimal("0.26067256")
    assert r.factores["factor_11"] == Decimal("0.21668545")
    assert r.factores["factor_10"] == Decimal("0E-8")


def test_redondeo_half_up():
    # 1/8 = 0.125 exacto; 1/3 = 0.333333333... -> 0.33333333; 2/3 -> 0.66666667
    r = calcular_factores({"monto_08": "1", "monto_09": "2"})
    assert r.factores["factor_08"] == Decimal("0.33333333")
    assert r.factores["factor_09"] == Decimal("0.66666667")
    assert r.suma_8_19 == Decimal("1.00000000")


def test_base_cero_deja_factores_en_cero():
    r = calcular_factores({"monto_20": "1000"})
    assert all(v == 0 for v in r.factores.values())
    assert r.avisos[0]["codigo"] == "ERR_ZERO_BASE"


def test_montos_fuera_de_base_pueden_dar_factor_mayor_que_1():
    # Columna 20 no está en la base: 3000/1000 = 3, que validar_factores rechaza (> 1).
    r = calcular_factores({"monto_08": "1000", "monto_20": "3000"})
    with pytest.raises(ErrorNegocio) as e:
        validar_factores(r.factores)
    assert e.value.codigo == "ERR_FACTOR_OUT_OF_RANGE"


def test_cp_fun_02_suma_mayor_que_1():
    with pytest.raises(ErrorNegocio) as e:
        validar_factores({"factor_08": "0.6", "factor_09": "0.25", "factor_11": "0.2"})
    assert e.value.codigo == "ERR_SUM_EXCEEDED"
    assert e.value.estado_http == 422
    assert e.value.diagnostico["exceso"] == "0.05000000"


def test_suma_exactamente_1_es_valida():
    assert validar_factores({"factor_08": "0.5", "factor_19": "0.5"}) == Decimal("1.00000000")


def test_factores_20_a_37_no_cuentan_en_la_suma():
    assert validar_factores({"factor_08": "1", "factor_20": "1", "factor_37": "1"}) == Decimal("1.00000000")


def test_mas_de_8_decimales():
    with pytest.raises(ErrorNegocio) as e:
        validar_factores({"factor_08": "0.123456789"})
    assert e.value.codigo == "ERR_INVALID_PRECISION"


def test_texto_invalido():
    with pytest.raises(ErrorNegocio) as e:
        calcular_factores({"monto_08": "$1.000"})
    assert e.value.codigo == "ERR_CSV_DATA_CORRUPTION"


def test_monto_negativo():
    with pytest.raises(ErrorNegocio) as e:
        calcular_factores({"monto_08": "-5"})
    assert e.value.codigo == "ERR_NEGATIVE_AMOUNT"
