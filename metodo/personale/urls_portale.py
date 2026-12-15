from django.urls import path

from . import portale

app_name = "portale"

urlpatterns = [
    path("", portale.home, name="home"),
    path("accedi/", portale.accedi, name="accedi"),
    path("esci/", portale.esci, name="esci"),
    path("documenti/<int:pk>/", portale.documento, name="documento"),
    path("dati/", portale.dati, name="dati"),
    path("password/", portale.password, name="password"),
    path("timbrature/", portale.timbrature_vista, name="timbrature"),
    path("richieste/", portale.richieste_vista, name="richieste"),
    path("richieste/<int:pk>/ritira/", portale.richiesta_ritira, name="richiesta_ritira"),
]
