from django.urls import path

from . import views

app_name = "configurazione"
urlpatterns = [
    path("", views.pagina, name="pagina"),
    path("storico/", views.storico, name="storico"),
    path("logo.png", views.logo, name="logo"),
    path("casella/prova/", views.prova_casella, name="prova_casella"),
    path("casella-ticket/prova/", views.prova_casella_ticket, name="prova_casella_ticket"),
    path("email/prova/", views.prova_email, name="prova_email"),
    path("tracciati/anteprima/", views.anteprima_tracciato, name="anteprima_tracciato"),
    path("tracciati/guida/", views.guida_tracciati, name="guida_tracciati"),
]
