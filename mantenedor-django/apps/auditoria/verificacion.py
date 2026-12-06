"""
Verificación de la cadena de hashes de la bitácora.

Para cada evento, MySQL recalcula SHA2(hash_anterior + texto canónico) con los
valores que hay HOY en la fila y lo compara con el hash guardado. Además se
comprueba que cada hash_anterior sea igual al hash del evento previo y que los
ids no tengan huecos. Si alguien modificó o borró un evento (por ejemplo,
desactivando los triggers), la verificación lo detecta.

Limitación (también en el diseño): quien tenga control total de la base podría
recalcular toda la cadena. Por eso el diseño propone copiar el último hash a un
lugar externo ("anclas"); esa parte no está implementada en esta versión.
"""
from django.db import connection

from .sql import HASH_GENESIS, texto_canonico


def verificar_cadena(limite=None):
    sql = (
        f"SELECT id_evento, hash_anterior, hash_evento, "
        f"SHA2(CONCAT(hash_anterior, {texto_canonico()}), 256) AS recalculado "
        f"FROM auditoria_evento ORDER BY id_evento"
    )
    if limite:
        sql += f" LIMIT {int(limite)}"
    problemas = []
    revisados = 0
    hash_previo = HASH_GENESIS
    id_previo = 0
    with connection.cursor() as c:
        c.execute(sql)
        for id_evento, hash_anterior, hash_evento, recalculado in c.fetchall():
            revisados += 1
            if id_evento != id_previo + 1:
                problemas.append({"id_evento": id_evento, "problema": f"Faltan eventos entre {id_previo} y {id_evento}."})
            if hash_anterior != hash_previo:
                problemas.append({"id_evento": id_evento, "problema": "El hash anterior no coincide con el evento previo."})
            if recalculado != hash_evento:
                problemas.append({"id_evento": id_evento, "problema": "El contenido del evento fue alterado."})
            hash_previo, id_previo = hash_evento, id_evento
        c.execute("SELECT ultimo_id, ultimo_hash FROM auditoria_cabeza_cadena WHERE id = 1")
        cabeza = c.fetchone()
    if cabeza and (cabeza[0] != id_previo or cabeza[1] != hash_previo) and not limite:
        problemas.append({"id_evento": cabeza[0], "problema": "La cabeza de la cadena no coincide con el último evento (¿borrado al final?)."})
    return {"eventos_revisados": revisados, "integra": not problemas, "problemas": problemas[:100],
            "ultimo_hash": hash_previo}
