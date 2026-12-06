# Mantenedor de Calificaciones Tributarias (nuam) — Django + MySQL

Proyecto universitario (Proyecto Integrado). Implementa el diseño de las Fases I y II del informe:
API REST con Django REST Framework y JWT, una página única (SPA) en HTML/JavaScript, y MySQL 8
con auditoría inmutable mediante triggers.

La explicación del código (qué hace cada componente y cómo funciona) está en el documento de
especificaciones del proyecto. Este archivo explica **cómo instalarlo y ejecutarlo**.

---

## 1. Qué necesitas instalar

| Programa | Versión | Para qué |
|---|---|---|
| Python | 3.10 a 3.13 (recomendado 3.12, como dice el informe; probado con 3.13) | Ejecutar Django |
| MySQL Community Server | 8.0.16 o superior (recomendado 8.4 LTS; probado con 8.0.46) | Base de datos |
| Navegador | Chrome, Edge, Firefox o Safari actuales | Usar la aplicación |
| Paquetes de Python | los de `requirements.txt` (se instalan con un comando) | Django, DRF, JWT, conector MySQL, pruebas |

Los paquetes de `requirements.txt` son: Django 5.2, djangorestframework, djangorestframework-simplejwt,
PyMySQL (con `cryptography`), python-dotenv, pytest y pytest-django. El conector PyMySQL está escrito solo
en Python, así que se instala igual en Windows, macOS y Linux sin compilar nada.

> Verifica las versiones en las páginas oficiales antes de instalar: pueden haber cambiado
> después del 01-12-2026, fecha en que se probó el proyecto.

### Instalar MySQL según tu sistema

**macOS** (con [Homebrew](https://brew.sh)):
```bash
brew install mysql@8.4          # si no existe esa fórmula: brew search mysql
brew services start mysql@8.4
mysql_secure_installation       # define la clave de root
```
Si `mysql` no se encuentra después de instalar, Homebrew indica el comando para agregarlo al PATH
(algo como `echo 'export PATH="/opt/homebrew/opt/mysql@8.4/bin:$PATH"' >> ~/.zshrc`).

**Windows**: descarga "MySQL Community Server" (versión 8.4 LTS) desde la página oficial de MySQL
(dev.mysql.com/downloads), instálalo con el asistente, elige una clave para root y deja marcada la
opción de iniciarlo como servicio. Usa "MySQL Command Line Client" o agrega la carpeta `bin` de MySQL
al PATH para usar el comando `mysql`.

**Linux (Ubuntu/Debian)**:
```bash
sudo apt update && sudo apt install mysql-server
sudo systemctl start mysql
```
En Ubuntu, root entra con `sudo mysql` en vez de `mysql -u root -p`.

---

## 2. Preparar el proyecto (una sola vez)

Abre una terminal en la carpeta `mantenedor-django`.

**1. Crear la base de datos y su usuario** (te pedirá la clave de root de MySQL). Antes, abre
`docs/crear_base.sql` y cambia `cambia-esta-clave` por una clave tuya:
```bash
mysql -u root -p < docs/crear_base.sql
```

**2. Crear el entorno virtual de Python e instalar los paquetes**

macOS / Linux:
```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```
Windows (PowerShell):
```powershell
py -m venv venv
venv\Scripts\Activate.ps1
pip install -r requirements.txt
```
(Si PowerShell bloquea el script, ejecuta antes `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.)

**3. Configurar el archivo `.env`**: copia `.env.example` como `.env` y escribe en `DB_PASSWORD`
la clave que pusiste en `crear_base.sql`. Cambia también `DJANGO_SECRET_KEY` por un texto largo al azar.

**4. Crear las tablas, triggers y procedimientos**
```bash
python manage.py migrate
```

**5. (Opcional) Cargar datos de demostración ficticios**
```bash
python manage.py cargar_datos_demo
```
Crea 4 usuarios, todos con la contraseña `Demo2026!`:

| Usuario | Rol | Institución |
|---|---|---|
| admin_nuam | Administrador NUAM (también entra a /admin/) | Bolsa |
| corredor_a | Corredor | Corredora Andes (ficticia) |
| corredor_b | Corredor | Corredora Pacífico (ficticia) |
| auditor | Auditor | Bolsa |

---

## 3. Ejecutar

Con el entorno virtual activado:
```bash
python manage.py runserver
```
Abre http://127.0.0.1:8000/ en el navegador.

- Administración de usuarios, instituciones, mercados e instrumentos: http://127.0.0.1:8000/admin/
  (con `admin_nuam` o con un superusuario creado con `python manage.py createsuperuser`).
- La API está en http://127.0.0.1:8000/api/v1/ (ver el documento de especificaciones).

Para detener el servidor: `Ctrl + C`.

## 4. Pruebas automáticas

```bash
python -m pytest
```
Crea una base temporal `test_mantenedor`, ejecuta 43 pruebas (cálculo, reglas, aislamiento,
carga masiva, auditoría, autenticación) y la conserva para la siguiente vez (`--reuse-db`).
Si cambias los modelos o las migraciones, usa `python -m pytest --create-db`.

## 5. Problemas comunes

| Mensaje | Causa y solución |
|---|---|
| `Access denied for user 'mantenedor'` | La clave del `.env` no coincide con la de `crear_base.sql`. |
| `You do not have the SUPER privilege and binary logging is enabled` | Falta `SET PERSIST log_bin_trust_function_creators = 1;` (está en `crear_base.sql`; ejecútalo como root). |
| `Can't connect to MySQL server on '127.0.0.1'` | MySQL no está iniciado (macOS: `brew services start mysql@8.4`; Windows: servicio "MySQL84"; Linux: `sudo systemctl start mysql`). |
| `cryptography package is required` | Ejecuta `pip install -r requirements.txt` de nuevo con el entorno virtual activado. |
| La página dice "Cargando…" y no avanza | Revisa la consola del navegador y que `runserver` siga corriendo. |

## 6. Estructura de carpetas

```
mantenedor-django/
├── manage.py               comandos de Django
├── requirements.txt        paquetes de Python
├── .env.example            plantilla de configuración
├── config/                 configuración (settings.py, urls.py)
├── apps/
│   ├── cuentas/            instituciones, usuarios, roles, login JWT
│   ├── catalogo/           mercados e instrumentos
│   ├── calificaciones/     calificaciones, motor de cálculo, reglas, API
│   ├── cargas/             carga masiva CSV (vista previa y confirmación)
│   └── auditoria/          bitácora inmutable (triggers MySQL), consultas del auditor
├── frontend/               la SPA (index.html, app.js, estilos.css)
├── tests/                  pruebas automáticas (pytest)
└── docs/crear_base.sql     script para crear la base y el usuario de MySQL
```
