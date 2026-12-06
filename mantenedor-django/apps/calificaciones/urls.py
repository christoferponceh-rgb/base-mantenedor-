from django.urls import path

from .views import CalcularView, CalificacionDetalleView, CalificacionHistorialView, CalificacionListaView

urlpatterns = [
    path("", CalificacionListaView.as_view(), name="calificaciones"),
    path("calcular/", CalcularView.as_view(), name="calcular"),
    path("<int:pk>/", CalificacionDetalleView.as_view(), name="calificacion-detalle"),
    path("<int:pk>/historial/", CalificacionHistorialView.as_view(), name="calificacion-historial"),
]
