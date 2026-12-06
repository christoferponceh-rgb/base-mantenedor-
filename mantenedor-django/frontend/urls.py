from django.urls import path
from django.views.generic import TemplateView

# La SPA es una sola página; la navegación interna usa #rutas en el navegador.
urlpatterns = [path("", TemplateView.as_view(template_name="frontend/index.html"), name="spa")]
