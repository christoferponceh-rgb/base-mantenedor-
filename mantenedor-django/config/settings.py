"""
Configuración de Django para el Mantenedor de Calificaciones Tributarias.

Los valores sensibles (clave secreta, contraseña de MySQL) se leen desde
variables de entorno o desde el archivo .env (ver .env.example).
"""
import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _bool(nombre, defecto=False):
    return os.environ.get(nombre, str(defecto)).strip().lower() in ("1", "true", "si", "sí", "yes")


SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "solo-para-desarrollo-cambiar-en-.env")
DEBUG = _bool("DJANGO_DEBUG", True)
ALLOWED_HOSTS = [h.strip() for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework_simplejwt",
    # Apps del proyecto (una por módulo de la arquitectura)
    "apps.cuentas",
    "apps.catalogo",
    "apps.auditoria",
    "apps.calificaciones",
    "apps.cargas",
    "frontend",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# --- Base de datos: MySQL 8.0+ con InnoDB -------------------------------
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.mysql",
        "NAME": os.environ.get("DB_NAME", "mantenedor"),
        "USER": os.environ.get("DB_USER", "mantenedor"),
        "PASSWORD": os.environ.get("DB_PASSWORD", ""),
        "HOST": os.environ.get("DB_HOST", "127.0.0.1"),
        "PORT": os.environ.get("DB_PORT", "3306"),
        "OPTIONS": {
            "charset": "utf8mb4",
            # Modo estricto: MySQL rechaza datos inválidos en vez de truncarlos.
            "init_command": "SET sql_mode='STRICT_TRANS_TABLES', time_zone='+00:00'",
            "isolation_level": "repeatable read",
        },
        "TEST": {
            "NAME": os.environ.get("DB_TEST_NAME", "test_mantenedor"),
            "CHARSET": "utf8mb4",
            "COLLATION": "utf8mb4_0900_ai_ci",
        },
    }
}

AUTH_USER_MODEL = "cuentas.Usuario"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "es-cl"
TIME_ZONE = "America/Santiago"
USE_I18N = True
USE_TZ = True  # en la base todo se guarda en UTC

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Límite de tamaño de archivo de carga masiva (10 MB, informe Fase II).
TAMANO_MAXIMO_CARGA = 10 * 1024 * 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = TAMANO_MAXIMO_CARGA + 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = TAMANO_MAXIMO_CARGA + 1024 * 1024

# --- Django REST Framework ----------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "EXCEPTION_HANDLER": "apps.calificaciones.errores.manejador_errores",
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 50,
    # Límite de solicitudes (OWASP API4): responde 429 al excederlo.
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.UserRateThrottle",
        "rest_framework.throttling.AnonRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "user": os.environ.get("LIMITE_SOLICITUDES_USUARIO", "120/min"),
        "anon": os.environ.get("LIMITE_SOLICITUDES_ANONIMO", "20/min"),
    },
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=30),
    "REFRESH_TOKEN_LIFETIME": timedelta(hours=8),
    "AUTH_HEADER_TYPES": ("Bearer",),
    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "user_id",
}

# --- Seguridad (cabeceras) ----------------------------------------------
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
SECURE_REFERRER_POLICY = "same-origin"
if not DEBUG:
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 31536000

# --- Reglas de negocio configurables -------------------------------------
# Los puntos en que el informe se contradice quedan como parámetros, para que
# el equipo pueda cambiar la decisión sin tocar el código.
MANTENEDOR = {
    # Redondeo a 8 decimales: ROUND_HALF_UP (0,5 sube). Decisión de Nara, 01-12-2026.
    "REDONDEO": "ROUND_HALF_UP",
    # ¿El administrador NUAM ve la bitácora completa? (Fase I: sí; Fase II: no por defecto)
    "ADMIN_VE_BITACORA": _bool("ADMIN_VE_BITACORA", True),
    # ¿El corredor ve la bitácora de Bolsa y de su corredora? (acuerdo 22-11; Fase II: no)
    "CORREDOR_VE_BITACORA": _bool("CORREDOR_VE_BITACORA", True),
    # Secuencia mínima (exclusiva) para instrumentos no inscritos.
    "SECUENCIA_MINIMA_NO_INSCRITO": 10000,
    # Bloqueo de cuenta por intentos fallidos (CP-SEC-04).
    "INTENTOS_MAXIMOS_LOGIN": 5,
    "MINUTOS_BLOQUEO_LOGIN": 15,
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"consola": {"class": "logging.StreamHandler"}},
    "loggers": {"seguridad": {"handlers": ["consola"], "level": "WARNING"}},
}
