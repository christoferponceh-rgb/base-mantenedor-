"""
Lectores de archivos de carga masiva.

Todos los formatos (CSV hoy; Excel y PDF en fases posteriores) implementan la
misma interfaz LectorArchivo y entregan filas con las MISMAS columnas. Así la
validación y el guardado no dependen del formato del archivo.

Para agregar Excel más adelante: crear una clase LectorExcel(LectorArchivo)
(por ejemplo con la librería openpyxl) y registrarla en LECTORES.
"""
import csv
import io
from abc import ABC, abstractmethod

from apps.calificaciones.calculo import ErrorNegocio
from apps.calificaciones.models import CAMPOS_FACTOR, CAMPOS_MONTO

# Columnas comunes a ambas modalidades (8) + 30 de factores o de montos = 38.
COLUMNAS_COMUNES = [
    "ejercicio", "mercado", "instrumento", "fecha_pago", "secuencia_evento",
    "descripcion", "dividendo", "tipo_sociedad",
]
COLUMNAS = {
    "FACTORES": COLUMNAS_COMUNES + CAMPOS_FACTOR,
    "MONTOS": COLUMNAS_COMUNES + CAMPOS_MONTO,
}
SEPARADOR = ","


class LectorArchivo(ABC):
    formato = ""
    version = ""

    @abstractmethod
    def leer(self, contenido: bytes, modalidad: str):
        """Devuelve una lista de (numero_fila, dict_columna_valor). Lanza ErrorNegocio si
        la estructura completa del archivo es inválida."""


class LectorCSV(LectorArchivo):
    formato = "CSV"
    version = "csv-1.0"

    def leer(self, contenido: bytes, modalidad: str):
        try:
            texto = contenido.decode("utf-8-sig")  # UTF-8, con o sin BOM (Excel lo agrega)
        except UnicodeDecodeError:
            raise ErrorNegocio("ERR_INVALID_CSV_STRUCTURE",
                               "El archivo no está en codificación UTF-8. Guárdelo como 'CSV UTF-8'.", 400)

        lector = csv.reader(io.StringIO(texto, newline=""), delimiter=SEPARADOR)
        try:
            encabezado = next(lector)
        except StopIteration:
            raise ErrorNegocio("ERR_INVALID_CSV_STRUCTURE", "El archivo está vacío.", 400)

        encabezado = [c.strip().lower() for c in encabezado]
        esperado = COLUMNAS[modalidad]
        if encabezado != esperado:
            faltan = [c for c in esperado if c not in encabezado]
            sobran = [c for c in encabezado if c not in esperado]
            raise ErrorNegocio(
                "ERR_INVALID_CSV_STRUCTURE",
                f"El archivo debe tener exactamente {len(esperado)} columnas separadas por coma, "
                "en el orden de la plantilla oficial. Descargue la plantilla y vuelva a cargar el archivo.",
                400,
                diagnostico={"columnas_recibidas": len(encabezado), "columnas_esperadas": len(esperado),
                             "faltan": faltan[:10], "sobran": sobran[:10]},
            )

        filas = []
        for numero, valores in enumerate(lector, start=2):  # la fila 1 es el encabezado
            if not any(v.strip() for v in valores):
                continue  # fila vacía
            if len(valores) != len(esperado):
                filas.append((numero, {"__error__": f"La fila tiene {len(valores)} columnas; se esperaban {len(esperado)}."}))
                continue
            filas.append((numero, {c: v.strip() for c, v in zip(esperado, valores)}))
        return filas


LECTORES = {"CSV": LectorCSV}


def plantilla_csv(modalidad: str) -> str:
    """Contenido de la plantilla oficial (encabezado + una fila de ejemplo)."""
    cols = COLUMNAS[modalidad]
    ejemplo = ["2026", "ACN", "EJEMPLO", "2026-05-15", "10001", "Dividendo ejemplo", "0", "A"]
    if modalidad == "FACTORES":
        ejemplo += ["0.50000000", "0.30000000"] + ["0.00000000"] * 28
    else:
        ejemplo += ["5000000", "3000000"] + ["0"] * 28
    salida = io.StringIO()
    w = csv.writer(salida, delimiter=SEPARADOR, lineterminator="\n")
    w.writerow(cols)
    w.writerow(ejemplo)
    return salida.getvalue()
