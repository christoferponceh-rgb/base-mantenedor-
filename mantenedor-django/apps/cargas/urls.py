from django.urls import path

from .views import CargaView, ConfirmarView, DescartarView, LoteView, PlantillaView

urlpatterns = [
    path("", CargaView.as_view(), name="cargas"),
    path("plantilla/", PlantillaView.as_view(), name="plantilla"),
    path("<int:pk>/", LoteView.as_view(), name="lote"),
    path("<int:pk>/confirmar/", ConfirmarView.as_view(), name="lote-confirmar"),
    path("<int:pk>/descartar/", DescartarView.as_view(), name="lote-descartar"),
]
