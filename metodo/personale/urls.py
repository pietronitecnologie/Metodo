from django.urls import path

from . import views

app_name = "personale"

urlpatterns = [
    path("", views.pagina, name="pagina"),
    path("dipendenti/", views.dipendenti, name="dipendenti"),
    path("dipendenti/nuovo/", views.nuovo, name="nuovo"),
    path("dipendenti/importa/", views.importa_lavoratori, name="importa_lavoratori"),
    path("dipendenti/<int:pk>/", views.dipendente, name="dipendente"),
    path("documenti/", views.documenti, name="documenti"),
    path("documenti/carica/", views.carica, name="carica"),
    path("documenti/<int:pk>/", views.documento, name="documento"),
    path("tracce/", views.tracce, name="tracce"),
    path("scadenze/", views.scadenze, name="scadenze"),
    path("scadenze/<int:pk>/", views.scadenza, name="scadenza"),
    path("tabelle/", views.tabelle, name="tabelle"),
    path("richieste/", views.richieste_vista, name="richieste"),
    path("richieste/<int:pk>/", views.richiesta, name="richiesta"),
    path("richieste/<int:pk>/decidi/", views.richiesta_decidi, name="richiesta_decidi"),
    path("ferie/", views.calendario_ferie, name="calendario_ferie"),
    path("ferie/excel/", views.ferie_excel, name="ferie_excel"),
    path("ferie/importa/", views.ferie_importa, name="ferie_importa"),
    path("calendario/", views.calendario_vista, name="calendario"),
    path("calendario/nuovo/", views.evento, name="evento_nuovo"),
    path("calendario/<int:pk>/", views.evento, name="evento"),
]
