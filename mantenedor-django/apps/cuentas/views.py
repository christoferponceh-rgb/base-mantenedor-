"""
Autenticación con JWT.

- POST /api/v1/auth/login/    {username, password} -> {access, refresh, usuario}
- POST /api/v1/auth/refresh/  {refresh} -> {access}
- GET  /api/v1/auth/yo/       datos del usuario conectado (rol, institución)

Tras 5 intentos fallidos la cuenta se bloquea 15 minutos (CP-SEC-04).
"""
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import authenticate
from django.utils import timezone
from rest_framework import serializers
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from apps.calificaciones.calculo import ErrorNegocio

from .models import Usuario


def datos_usuario(u):
    return {
        "username": u.username,
        "nombre": u.get_full_name() or u.username,
        "rol": u.rol,
        "rol_nombre": u.get_rol_display(),
        "institucion": u.institucion_id,
        "institucion_nombre": u.institucion.nombre if u.institucion else "",
        "institucion_tipo": u.institucion.tipo_institucion if u.institucion else "",
    }


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    password = serializers.CharField(max_length=128, trim_whitespace=False)


class LoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [AnonRateThrottle]

    def post(self, request):
        s = LoginSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        username = s.validated_data["username"]
        cfg = settings.MANTENEDOR
        ahora = timezone.now()

        cuenta = Usuario.objects.filter(username=username).first()
        if cuenta and cuenta.bloqueado_hasta and cuenta.bloqueado_hasta > ahora:
            minutos = int((cuenta.bloqueado_hasta - ahora).total_seconds() // 60) + 1
            raise ErrorNegocio("ERR_ACCOUNT_LOCKED",
                               f"Cuenta bloqueada por intentos fallidos. Intente en {minutos} minuto(s).", 403)

        usuario = authenticate(request, username=username, password=s.validated_data["password"])
        if usuario is None:
            if cuenta:
                cuenta.intentos_fallidos += 1
                if cuenta.intentos_fallidos >= cfg["INTENTOS_MAXIMOS_LOGIN"]:
                    cuenta.bloqueado_hasta = ahora + timedelta(minutes=cfg["MINUTOS_BLOQUEO_LOGIN"])
                    cuenta.intentos_fallidos = 0
                cuenta.save(update_fields=["intentos_fallidos", "bloqueado_hasta"])
            raise ErrorNegocio("ERR_AUTH_FAILED", "Usuario o contraseña incorrectos.", 401)

        usuario.intentos_fallidos = 0
        usuario.bloqueado_hasta = None
        usuario.last_login = ahora
        usuario.save(update_fields=["intentos_fallidos", "bloqueado_hasta", "last_login"])

        refresh = RefreshToken.for_user(usuario)
        refresh["rol"] = usuario.rol
        return Response({
            "access": str(refresh.access_token),
            "refresh": str(refresh),
            "usuario": datos_usuario(usuario),
        })


class YoView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(datos_usuario(request.user))
