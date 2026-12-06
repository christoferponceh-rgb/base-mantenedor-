"""
SQL de MySQL para la auditoría inmutable y el aislamiento de datos.

Se ejecuta desde la migración apps/auditoria/migrations/0002_triggers.py.
Cada elemento de las listas es UNA sentencia: Django la envía tal cual, sin
partirla, por eso los procedimientos no necesitan DELIMITER.

Piezas:
1. sp_iniciar_contexto / sp_limpiar_contexto: la aplicación indica QUÉ usuario
   hace el cambio y CÓMO (manual o carga). El rol y la institución se leen de la
   tabla usuario, no de lo que diga la aplicación.
2. sp_registrar_evento: inserta un evento encadenado por hash.
3. Triggers en calificacion y calificacion_monto que llaman a sp_registrar_evento.
4. Trigger de respaldo: rechaza escrituras cuyo dueño no sea la institución del
   usuario del contexto (aislamiento por corredora).
5. Triggers que impiden UPDATE y DELETE en las tablas de auditoría e historial.
"""

from apps.calificaciones.models import CAMPOS_FACTOR, CAMPOS_MONTO

HASH_GENESIS = "0" * 64

# Texto canónico de un evento. El hash es SHA2(hash_anterior + texto).
# La misma expresión se usa para verificar la cadena (ver verificacion.py).
def texto_canonico(prefijo=""):
    p = prefijo
    return (
        f"CONCAT_WS('|', CAST({p}id_evento AS CHAR), CAST({p}ocurrido_en AS CHAR), {p}usuario, "
        f"{p}rol, {p}id_institucion_usuario, {p}metodo, IFNULL(CAST({p}id_lote AS CHAR), ''), "
        f"{p}tabla, {p}operacion, {p}id_propietario_dato, {p}clave_registro, {p}codigo_instrumento, "
        f"{p}valores_antes, {p}valores_despues)"
    )


SP_REGISTRAR_EVENTO = """
CREATE PROCEDURE sp_registrar_evento(
    IN p_tabla VARCHAR(30), IN p_operacion VARCHAR(12), IN p_dueno VARCHAR(20),
    IN p_clave VARCHAR(200), IN p_instrumento VARCHAR(50),
    IN p_antes LONGTEXT, IN p_despues LONGTEXT)
SQL SECURITY DEFINER
BEGIN
    DECLARE v_id BIGINT;
    DECLARE v_prev CHAR(64);
    DECLARE v_ts DATETIME(6);
    DECLARE v_usuario VARCHAR(150);
    DECLARE v_rol VARCHAR(12);
    DECLARE v_inst VARCHAR(20);
    DECLARE v_metodo VARCHAR(12);
    DECLARE v_texto LONGTEXT;

    -- Bloquea la cabeza de la cadena: serializa los eventos y da ids sin huecos.
    SELECT ultimo_id, ultimo_hash INTO v_id, v_prev
      FROM auditoria_cabeza_cadena WHERE id = 1 FOR UPDATE;

    SET v_id = v_id + 1;
    SET v_ts = UTC_TIMESTAMP(6);
    SET v_usuario = IFNULL(@app_usuario, CURRENT_USER());
    SET v_rol = IFNULL(@app_rol, '');
    SET v_inst = IFNULL(@app_institucion, '');
    SET v_metodo = IFNULL(@app_metodo, 'SQL_DIRECTO');

    SET v_texto = CONCAT_WS('|', CAST(v_id AS CHAR), CAST(v_ts AS CHAR), v_usuario, v_rol, v_inst,
                            v_metodo, IFNULL(CAST(@app_lote AS CHAR), ''), p_tabla, p_operacion,
                            p_dueno, p_clave, IFNULL(p_instrumento, ''), IFNULL(p_antes, ''),
                            IFNULL(p_despues, ''));

    INSERT INTO auditoria_evento (
        id_evento, ocurrido_en, usuario, rol, id_institucion_usuario, metodo, id_lote, tabla,
        operacion, id_propietario_dato, clave_registro, codigo_instrumento,
        valores_antes, valores_despues, hash_anterior, hash_evento)
    VALUES (
        v_id, v_ts, v_usuario, v_rol, v_inst, v_metodo, @app_lote, p_tabla,
        p_operacion, p_dueno, p_clave, IFNULL(p_instrumento, ''),
        IFNULL(p_antes, ''), IFNULL(p_despues, ''), v_prev, SHA2(CONCAT(v_prev, v_texto), 256));

    UPDATE auditoria_cabeza_cadena
       SET ultimo_id = v_id, ultimo_hash = SHA2(CONCAT(v_prev, v_texto), 256)
     WHERE id = 1;
END
"""

SP_INICIAR_CONTEXTO = """
CREATE PROCEDURE sp_iniciar_contexto(IN p_id_usuario BIGINT, IN p_metodo VARCHAR(12), IN p_lote BIGINT)
SQL SECURITY DEFINER
BEGIN
    DECLARE v_usuario VARCHAR(150) DEFAULT NULL;
    DECLARE v_rol VARCHAR(12) DEFAULT NULL;
    DECLARE v_inst VARCHAR(20) DEFAULT NULL;

    SELECT username, rol, institucion_id INTO v_usuario, v_rol, v_inst
      FROM usuario WHERE id = p_id_usuario AND is_active = 1;

    IF v_usuario IS NULL THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'ERR_CONTEXTO: usuario inexistente o inactivo';
    END IF;

    SET @app_usuario = v_usuario;
    SET @app_rol = v_rol;
    SET @app_institucion = v_inst;
    SET @app_metodo = p_metodo;
    SET @app_lote = p_lote;
END
"""

SP_LIMPIAR_CONTEXTO = """
CREATE PROCEDURE sp_limpiar_contexto()
BEGIN
    SET @app_usuario = NULL;
    SET @app_rol = NULL;
    SET @app_institucion = NULL;
    SET @app_metodo = NULL;
    SET @app_lote = NULL;
END
"""


def _json_fila(alias, columnas):
    partes = ", ".join(f"'{c}', {alias}.{c}" for c in columnas)
    return f"CAST(JSON_OBJECT({partes}) AS CHAR)"


COLUMNAS_CALIFICACION = [
    "id", "id_propietario_dato", "ejercicio", "codigo_mercado", "instrumento_id",
    "secuencia_evento", "fecha_pago", "descripcion", "numero_dividendo", "tipo_sociedad",
    "metodo_actualizacion", "version", "id_lote",
] + CAMPOS_FACTOR


def _clave_calificacion(alias):
    return (
        f"CONCAT_WS('|', {alias}.id_propietario_dato, {alias}.ejercicio, {alias}.codigo_mercado, "
        f"(SELECT codigo_instrumento FROM instrumento WHERE id = {alias}.instrumento_id), "
        f"{alias}.secuencia_evento)"
    )


def _instr(alias):
    return f"(SELECT codigo_instrumento FROM instrumento WHERE id = {alias}.instrumento_id)"


def _triggers_calificacion():
    sql = []
    for evento, operacion, antes, despues, fila in [
        ("INSERT", "ALTA", "NULL", _json_fila("NEW", COLUMNAS_CALIFICACION), "NEW"),
        ("UPDATE", "MODIFICACION", _json_fila("OLD", COLUMNAS_CALIFICACION),
         _json_fila("NEW", COLUMNAS_CALIFICACION), "NEW"),
        ("DELETE", "BAJA", _json_fila("OLD", COLUMNAS_CALIFICACION), "NULL", "OLD"),
    ]:
        sql.append(f"""
CREATE TRIGGER trg_calificacion_aud_{evento.lower()} AFTER {evento} ON calificacion
FOR EACH ROW
BEGIN
    CALL sp_registrar_evento('calificacion', '{operacion}', {fila}.id_propietario_dato,
        {_clave_calificacion(fila)}, {_instr(fila)}, {antes}, {despues});
END
""")
    return sql


def _triggers_monto():
    columnas = ["calificacion_id"] + CAMPOS_MONTO
    # La clave se toma de la calificación a la que pertenecen los montos.
    def clave(fila):
        return (
            f"(SELECT CONCAT_WS('|', c.id_propietario_dato, c.ejercicio, c.codigo_mercado, "
            f"i.codigo_instrumento, c.secuencia_evento) FROM calificacion c "
            f"JOIN instrumento i ON i.id = c.instrumento_id WHERE c.id = {fila}.calificacion_id)"
        )

    def dueno(fila):
        return f"(SELECT id_propietario_dato FROM calificacion WHERE id = {fila}.calificacion_id)"

    def instr(fila):
        return (f"(SELECT i.codigo_instrumento FROM calificacion c JOIN instrumento i "
                f"ON i.id = c.instrumento_id WHERE c.id = {fila}.calificacion_id)")

    sql = []
    for evento, operacion, antes, despues, fila in [
        ("INSERT", "ALTA", "NULL", _json_fila("NEW", columnas), "NEW"),
        ("UPDATE", "MODIFICACION", _json_fila("OLD", columnas), _json_fila("NEW", columnas), "NEW"),
        ("DELETE", "BAJA", _json_fila("OLD", columnas), "NULL", "OLD"),
    ]:
        sql.append(f"""
CREATE TRIGGER trg_monto_aud_{evento.lower()} AFTER {evento} ON calificacion_monto
FOR EACH ROW
BEGIN
    CALL sp_registrar_evento('calificacion_monto', '{operacion}', IFNULL({dueno(fila)}, ''),
        IFNULL({clave(fila)}, CONCAT('calificacion_id=', {fila}.calificacion_id)),
        {instr(fila)}, {antes}, {despues});
END
""")
    return sql


def _trigger_respaldo(evento, filas):
    """Rechaza escrituras sobre datos de otra institución (respaldo del aislamiento)."""
    condiciones = "\n".join(
        f"""    IF @app_rol IS NOT NULL AND {f}.id_propietario_dato <> IFNULL(@app_institucion, '') THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'ERR_BOLA_VIOLATION: el dato pertenece a otra institucion';
    END IF;"""
        for f in filas
    )
    return f"""
CREATE TRIGGER trg_calificacion_aislamiento_{evento.lower()} BEFORE {evento} ON calificacion
FOR EACH ROW
BEGIN
    IF @app_rol = 'AUDITOR' THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'ERR_FORBIDDEN_OPERATION: el auditor no modifica calificaciones';
    END IF;
{condiciones}
END
"""


def _trigger_inmutable(tabla, evento):
    return f"""
CREATE TRIGGER trg_{tabla}_no_{evento.lower()} BEFORE {evento} ON {tabla}
FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'ERR_AUDITORIA_INMUTABLE: la tabla {tabla} solo admite inserciones';
END
"""


TABLAS_INMUTABLES = ["auditoria_evento", "auditoria_consulta", "calificacion_historial"]


def sentencias_crear():
    sql = [
        f"INSERT INTO auditoria_cabeza_cadena (id, ultimo_id, ultimo_hash) VALUES (1, 0, '{HASH_GENESIS}')",
        SP_REGISTRAR_EVENTO,
        SP_INICIAR_CONTEXTO,
        SP_LIMPIAR_CONTEXTO,
    ]
    sql += _triggers_calificacion()
    sql += _triggers_monto()
    sql.append(_trigger_respaldo("INSERT", ["NEW"]))
    sql.append(_trigger_respaldo("UPDATE", ["OLD", "NEW"]))
    sql.append(_trigger_respaldo("DELETE", ["OLD"]))
    for tabla in TABLAS_INMUTABLES:
        sql.append(_trigger_inmutable(tabla, "UPDATE"))
        sql.append(_trigger_inmutable(tabla, "DELETE"))
    return sql


def sentencias_borrar():
    sql = []
    for tabla in TABLAS_INMUTABLES:
        sql.append(f"DROP TRIGGER IF EXISTS trg_{tabla}_no_update")
        sql.append(f"DROP TRIGGER IF EXISTS trg_{tabla}_no_delete")
    for ev in ("insert", "update", "delete"):
        sql.append(f"DROP TRIGGER IF EXISTS trg_calificacion_aislamiento_{ev}")
        sql.append(f"DROP TRIGGER IF EXISTS trg_calificacion_aud_{ev}")
        sql.append(f"DROP TRIGGER IF EXISTS trg_monto_aud_{ev}")
    sql += [
        "DROP PROCEDURE IF EXISTS sp_limpiar_contexto",
        "DROP PROCEDURE IF EXISTS sp_iniciar_contexto",
        "DROP PROCEDURE IF EXISTS sp_registrar_evento",
        "DELETE FROM auditoria_cabeza_cadena WHERE id = 1",
    ]
    return sql
