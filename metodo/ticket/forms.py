from __future__ import annotations

import datetime as dt
import re
from typing import Any

from django import forms
from django.db.models import Q, QuerySet

from metodo.ordini.models import Ordine, RigaOrdine
from metodo.ordini.selezione import CampoOrdine

from . import servizi
from .models import Categoria, Priorita, Stato, Ticket


class CampoUtente(forms.ModelChoiceField):
    def label_from_instance(self, obj: Any) -> str:
        return servizi.nome(obj)


class NuovoTicketForm(forms.ModelForm):
    ordine = CampoOrdine(required=False, help_text="Facoltativo: l'ordine a cui si riferisce il ticket.")
    assegnato_a = CampoUtente(queryset=None, required=False, label="Assegna a", empty_label="— nessuno —")
    committente = forms.ModelChoiceField(
        queryset=None,
        required=False,
        label="Cliente",
        empty_label=None,
        help_text="Il cliente a cui appartiene il ticket (con un ordine, è quello dell'ordine).",
    )

    class Meta:
        model = Ticket
        fields = ["titolo", "categoria", "priorita", "committente", "ordine", "riga", "descrizione", "assegnato_a"]
        widgets = {"descrizione": forms.Textarea(attrs={"rows": 5})}

    def __init__(
        self,
        *args: Any,
        ordine: Ordine | None = None,
        ordini: Any = None,
        corrente: Any = None,
        clienti: Any = None,
        **kw: Any,
    ) -> None:
        super().__init__(*args, **kw)
        self.fields["ordine"].base = ordini  # v3: solo gli ordini dei committenti visibili
        # Il cliente si sceglie solo lavorando su «tutti» con più clienti; altrimenti è quello corrente.
        self.corrente = corrente
        if corrente is not None or clienti is None or clienti.count() < 2:
            self.corrente = corrente or (clienti.first() if clienti is not None else None)
            del self.fields["committente"]
        else:
            self.fields["committente"].queryset = clienti
            self.fields["committente"].required = True
        self.fields["assegnato_a"].queryset = servizi.incaricabili()
        ordine = ordine or self._ordine_scritto()
        righe: QuerySet[RigaOrdine] = RigaOrdine.objects.none()
        if ordine is not None:
            self.fields["ordine"].initial = ordine
            righe = RigaOrdine.objects.filter(ordine=ordine).order_by("n_riga")
        self.fields["riga"].queryset = righe
        self.fields["riga"].required = False
        self.fields["riga"].empty_label = "— tutto l'ordine —"
        self.fields["riga"].label_from_instance = lambda r: f"{r.n_riga} · {r.articolo} × {r.qta.normalize():f}"
        self.fields["riga"].help_text = "Facoltativa: la riga dell'ordine interessata."
        for nome, campo in self.fields.items():
            if nome != "ordine":
                classe = "form-select" if isinstance(campo.widget, forms.Select) else "form-control"
                campo.widget.attrs.setdefault("class", classe)

    def dati_ticket(self) -> dict[str, Any]:
        dati = dict(self.cleaned_data)
        dati.setdefault("committente", self.corrente)
        return dati

    def _ordine_scritto(self) -> Ordine | None:
        valore = self.data.get("ordine") if self.is_bound else None
        try:
            return self.fields["ordine"].to_python(valore) if valore else None
        except forms.ValidationError:
            return None


class CommentoForm(forms.Form):
    testo = forms.CharField(label="Commento", widget=forms.Textarea(attrs={"rows": 3, "class": "form-control"}))


STATI_FILTRO = [("aperti", "Non chiusi"), ("", "Tutti"), *Stato.choices, ("ritardo", "In ritardo")]


class FiltriTicketForm(forms.Form):
    q = forms.CharField(
        required=False, label="Cerca", widget=forms.TextInput(attrs={"placeholder": "N°, titolo, testo…"})
    )
    ordine = forms.CharField(required=False, label="Ordine", widget=forms.TextInput(attrs={"placeholder": "Ordine"}))
    stato = forms.ChoiceField(required=False, choices=STATI_FILTRO, initial="aperti")
    categoria = forms.ChoiceField(required=False, choices=[("", "Categoria"), *Categoria.choices])
    priorita = forms.ChoiceField(required=False, label="Priorità", choices=[("", "Priorità"), *Priorita.choices])
    chi = forms.ChoiceField(
        required=False,
        label="Di chi",
        choices=[
            ("", "Di tutti"),
            ("miei", "Assegnati a me"),
            ("aperti_da_me", "Aperti da me"),
            ("liberi", "Non assegnati"),
        ],
    )
    mese = forms.CharField(required=False, label="Mese di apertura", widget=forms.TextInput(attrs={"type": "month"}))
    dal = forms.DateField(required=False, label="Aperti dal", widget=forms.DateInput(attrs={"type": "date"}))
    al = forms.DateField(required=False, label="Aperti al", widget=forms.DateInput(attrs={"type": "date"}))
    vista = forms.ChoiceField(required=False, choices=[("", "Elenco"), ("mese", "Mese")], widget=forms.HiddenInput)

    def clean_mese(self) -> dt.date | None:
        valore = (self.cleaned_data.get("mese") or "").strip()
        if not valore:
            return None
        if not re.fullmatch(r"\d{4}-\d{2}", valore) or not 1 <= int(valore[5:]) <= 12:
            raise forms.ValidationError("Mese non valido (AAAA-MM).")
        return dt.date(int(valore[:4]), int(valore[5:]), 1)

    def __init__(self, *args: Any, **kw: Any) -> None:
        super().__init__(*args, **kw)
        # Filtri compatti su una riga: niente etichette sopra, le dicono segnaposto, prima voce e titolo.
        larghezze = {
            "q": "10rem",
            "ordine": "5rem",
            "stato": "7.5rem",
            "categoria": "8rem",
            "priorita": "7rem",
            "chi": "8rem",
            "mese": "8.5rem",
            "dal": "8.25rem",
            "al": "8.25rem",
        }
        for nome, campo in self.fields.items():
            sel = isinstance(campo.widget, forms.Select)
            attrs = campo.widget.attrs
            attrs.setdefault("class", "form-select form-select-sm" if sel else "form-control form-control-sm")
            attrs.setdefault("aria-label", campo.label or nome)
            attrs.setdefault("title", campo.label or nome)
            if nome in larghezze:
                attrs["style"] = f"width:{larghezze[nome]};flex:0 0 auto"
        self.fields["q"].widget.attrs["placeholder"] = "Cerca n°, titolo, testo"
        for nome in ("mese", "dal", "al"):
            self.fields[nome].widget.attrs["class"] = "form-control"  # dentro un input-group-sm

    def filtra(self, qs: QuerySet[Ticket], utente: Any) -> tuple[QuerySet[Ticket], bool]:
        """(ticket filtrati, solo_in_ritardo): il ritardo dipende dalle ore, si filtra dopo il calcolo."""
        d = self.cleaned_data if self.is_valid() else {"stato": "aperti"}
        stato = d.get("stato", "aperti") if self.is_bound else "aperti"
        if stato in ("aperti", "ritardo"):
            qs = qs.aperti()
        elif stato:
            qs = qs.filter(stato=stato)
        if q := (d.get("q") or "").strip():
            filtro = Q(titolo__icontains=q) | Q(descrizione__icontains=q) | Q(eventi__testo__icontains=q)
            if q.lstrip("#").isdigit():
                filtro |= Q(pk=int(q.lstrip("#")))
            qs = qs.filter(filtro).distinct()
        if o := (d.get("ordine") or "").strip():
            qs = qs.filter(ordine__numero__icontains=o.split(".")[-1].split("-")[0] or o)
        if d.get("categoria"):
            qs = qs.filter(categoria=d["categoria"])
        if d.get("priorita"):
            qs = qs.filter(priorita=d["priorita"])
        match d.get("chi"):
            case "miei":
                qs = qs.filter(assegnato_a=utente)
            case "aperti_da_me":
                qs = qs.filter(aperto_da=utente)
            case "liberi":
                qs = qs.filter(assegnato_a__isnull=True)
        if mese := d.get("mese"):
            qs = qs.filter(aperto_il__date__year=mese.year, aperto_il__date__month=mese.month)
        if d.get("dal"):
            qs = qs.filter(aperto_il__date__gte=d["dal"])
        if d.get("al"):
            qs = qs.filter(aperto_il__date__lte=d["al"])
        return qs, stato == "ritardo"
