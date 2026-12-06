from django.urls import path
from rest_framework.routers import SimpleRouter

from .views import ConsultaViewSet, EventoViewSet, VerificarView

router = SimpleRouter()
router.register("eventos", EventoViewSet, basename="evento")
router.register("consultas", ConsultaViewSet, basename="consulta")

urlpatterns = [path("verificar/", VerificarView.as_view(), name="verificar")] + router.urls
