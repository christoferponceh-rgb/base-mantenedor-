from django.urls import path

from .views import InstrumentosView, MercadosView

urlpatterns = [
    path("mercados/", MercadosView.as_view()),
    path("instrumentos/", InstrumentosView.as_view()),
]
