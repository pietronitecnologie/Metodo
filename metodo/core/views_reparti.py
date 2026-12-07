"""Reparti: gestiti da Metodo v2 (prima solo dall'admin di Django)."""

from django import forms
from django.contrib import messages
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from metodo.ordini.servizi import OperazioneNonConsentita

from . import reparti as servizi
from .models import Reparto
from .permessi import F, richiede_permesso


class RepartoForm(forms.ModelForm):
    class Meta:
        model = Reparto
        fields = ["codice", "nome", "soglia_ore_settimanali", "gruppo_report", "committenti", "area_impianto", "attivo"]
        widgets = {"committenti": forms.CheckboxSelectMultiple}
        help_texts = {
            "soglia_ore_settimanali": "Ore di lavoro disponibili in una settimana: base della pianificazione.",
        }

    def __init__(self, *args, **kwargs) -> None:  # type: ignore[no-untyped-def]
        super().__init__(*args, **kwargs)
        from metodo.committenti.models import Committente

        attivi = Committente.objects.filter(attivo=True)
        if attivi.count() > 1:
            self.fields["committenti"].queryset = attivi
            self.fields["committenti"].help_text = (
                "I clienti per cui lavora il reparto: nel piano e nei tabulati di un cliente compaiono solo i suoi "
                "reparti. Nessuno = tutti."
            )
        else:
            del self.fields["committenti"]  # con un solo cliente non serve

    def clean_codice(self) -> str:
        return self.cleaned_data["codice"].strip().upper()


@richiede_permesso(F.REPARTI)
def lista(request: HttpRequest) -> HttpResponse:
    """Reparti con gli articoli e gli ordini assegnati (ordini: dei clienti scelti in alto)."""
    from django.db.models import Count, OuterRef, Subquery
    from django.db.models.functions import Coalesce

    from metodo.committenti import servizi as committenti
    from metodo.ordini.models import Ordine, StatoOrdine

    ordini = committenti.filtra(Ordine.objects.filter(reparto=OuterRef("pk")), request).order_by().values("reparto")
    chiusi = [StatoOrdine.CONSEGNATO, StatoOrdine.ANNULLATO]
    reparti = Reparto.objects.annotate(
        n_articoli=Count("articoli", distinct=True),
        n_ordini=Coalesce(Subquery(ordini.annotate(n=Count("pk")).values("n")), 0),
        n_ordini_aperti=Coalesce(Subquery(ordini.exclude(stato__in=chiusi).annotate(n=Count("pk")).values("n")), 0),
    ).order_by("-attivo", "nome")
    return render(request, "anagrafiche/reparti.html", {"reparti": reparti})


@richiede_permesso(F.REPARTI)
def modifica(request: HttpRequest, pk: int | None = None) -> HttpResponse:
    reparto = get_object_or_404(Reparto, pk=pk) if pk else None
    form = RepartoForm(request.POST or None, instance=reparto)
    if request.method == "POST" and form.is_valid():
        r = form.save()
        messages.success(request, f"Reparto {r.nome} salvato.")
        return redirect("reparti:lista")
    return render(
        request,
        "anagrafiche/modulo.html",
        {
            "form": form,
            "titolo": f"Reparto {reparto.nome}" if reparto else "Nuovo reparto",
            "indietro": reverse("reparti:lista"),
            "etichetta_indietro": "Reparti",
            "elimina": reverse("reparti:elimina", args=[reparto.pk]) if reparto else "",
        },
    )


@richiede_permesso(F.REPARTI)
def elimina(request: HttpRequest, pk: int) -> HttpResponse:
    """Elimina il reparto; se è usato, sposta tutto in un altro reparto (unione di reparti)."""
    reparto = get_object_or_404(Reparto, pk=pk)
    if request.method == "POST":
        dest = request.POST.get("destinazione", "")
        try:
            messaggio = servizi.elimina(request.user, reparto.pk, int(dest) if dest.isdigit() else None)
        except OperazioneNonConsentita as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, messaggio)
            return redirect("reparti:lista")
    usi = servizi.usi(reparto)
    return render(
        request,
        "anagrafiche/reparto_elimina.html",
        {
            "reparto": reparto,
            "usi": usi,
            "serve_destinazione": any(u["serve_destinazione"] for u in usi),
            "altri": Reparto.objects.exclude(pk=reparto.pk).order_by("-attivo", "nome"),
        },
    )
