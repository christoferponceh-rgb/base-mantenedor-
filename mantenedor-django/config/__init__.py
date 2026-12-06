# Si mysqlclient no se pudo instalar (pasa a veces en macOS o Windows),
# se usa PyMySQL, un conector escrito solo en Python, como reemplazo.
try:
    import MySQLdb  # noqa: F401  (mysqlclient)
except ImportError:  # pragma: no cover
    try:
        import pymysql

        pymysql.install_as_MySQLdb()
    except ImportError:
        pass
