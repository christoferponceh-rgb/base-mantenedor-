-- Ejecutar UNA vez como administrador de MySQL (usuario root):
--   mysql -u root -p < docs/crear_base.sql
-- Cambia 'cambia-esta-clave' por una clave tuya y ponla también en el archivo .env.

CREATE DATABASE IF NOT EXISTS mantenedor CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;

CREATE USER IF NOT EXISTS 'mantenedor'@'localhost' IDENTIFIED BY 'cambia-esta-clave';
CREATE USER IF NOT EXISTS 'mantenedor'@'127.0.0.1' IDENTIFIED BY 'cambia-esta-clave';

-- Permisos sobre la base del sistema y sobre la base temporal de las pruebas.
GRANT ALL PRIVILEGES ON mantenedor.*      TO 'mantenedor'@'localhost', 'mantenedor'@'127.0.0.1';
GRANT ALL PRIVILEGES ON test_mantenedor.* TO 'mantenedor'@'localhost', 'mantenedor'@'127.0.0.1';
FLUSH PRIVILEGES;

-- Las migraciones crean triggers y procedimientos. Con el registro binario
-- activado (lo normal en MySQL 8), un usuario sin privilegio SUPER solo puede
-- crearlos si esta opción está activa. SET PERSIST la mantiene tras reiniciar.
SET PERSIST log_bin_trust_function_creators = 1;
