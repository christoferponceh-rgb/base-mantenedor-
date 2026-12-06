"""
Contexto de base de datos para cada operación de escritura.

Uso:
    with contexto_bd(usuario, metodo="MANUAL"):
        ... guardar o borrar calificaciones ...

Hace tres cosas:
1. Abre una transacción (todo o nada para ESA operación).
2. Llama a sp_iniciar_contexto, que lee el rol y la institución del usuario
   desde la tabla usuario y los deja en variables de sesión de MySQL
   (@app_usuario, @app_rol, ...). Los triggers de auditoría y aislamiento las
   usan.
3. Al terminar (bien o mal) llama a sp_limpiar_contexto, para que una conexión
   reutilizada no herede al usuario anterior.
"""
from contextlib import contextmanager

from django.db import connection, transaction


@contextmanager
def contexto_bd(usuario, metodo="MANUAL", id_lote=None):
    try:
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("CALL sp_iniciar_contexto(%s, %s, %s)", [usuario.pk, metodo, id_lote])
            yield
    finally:
        # Las variables de sesión no son transaccionales: se limpian siempre.
        with connection.cursor() as cursor:
            cursor.execute("CALL sp_limpiar_contexto()")


@contextmanager
def savepoint():
    """Punto de guardado: si falla una fila de una carga, se deshace solo esa fila."""
    with transaction.atomic():
        yield
