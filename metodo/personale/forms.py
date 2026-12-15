from __future__ import annotations

from typing import Any

from django import forms

from metodo.timbrature.models import Causale, Lavoratore

from .models import (
    CategoriaDocumento,
    Dipendente,
    EventoCalendario,
    Scadenza,
    TipoRichiesta,
    TipoScadenza,
    VersoTimbratura,
)


def _stile(form: forms.BaseForm) -> None:
    for campo in form.fields.values():
        w = campo.widget
        if isinstance(w, forms.CheckboxInput):
            w.attrs.setdefault("class", "form-check-input")
        elif isinstance(w, forms.Select | forms.SelectMultiple):
            w.attrs.setdefault("class", "form-select form-select-sm")
        else:
            w.attrs.setdefault("class", "form-control form-control-sm")


DATA = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
ORA = forms.TimeInput(attrs={"type": "time"}, format="%H:%M")


class DipendenteForm(forms.ModelForm):
    """Anagrafica del dipendente. Nome, cognome e matricola sono del suo lavoratore: salvando si aggiornano lì
    (valgono anche nelle timbrature) e la matricola resta unica."""

    nome = forms.CharField(label="nome", max_length=60)
    cognome = forms.CharField(label="cognome", max_length=60)
    matricola = forms.CharField(label="matricola", max_length=30, help_text="È anche l'accesso al portale.")

    class Meta:
        model = Dipendente
        fields = [
            "codice_fiscale",
            "data_nascita",
            "luogo_nascita",
            "indirizzo",
            "cap",
            "citta",
            "provincia",
            "telefono",
            "email",
            "iban",
            "mansione",
            "livello",
            "ccnl",
            "tipo_contratto",
            "data_assunzione",
            "scadenza_contratto",
            "data_cessazione",
            "note_interne",
            "attivo",
        ]
        widgets = {
            "data_nascita": DATA,
            "data_assunzione": DATA,
            "scadenza_contratto": DATA,
            "data_cessazione": DATA,
            "note_interne": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args: Any, **kw: Any) -> None:
        super().__init__(*args, **kw)
        lav = self.instance.lavoratore if self.instance.pk else None
        if lav is not None:
            for campo in ("nome", "cognome", "matricola"):
                self.fields[campo].initial = getattr(lav, campo)
        _stile(self)

    def clean_nome(self) -> str:
        return self.cleaned_data["nome"].strip()

    def clean_cognome(self) -> str:
        return self.cleaned_data["cognome"].strip()

    def clean_matricola(self) -> str:
        matricola = self.cleaned_data["matricola"].strip()
        lav = self.instance.lavoratore
        if Dipendente.objects.filter(matricola__iexact=matricola).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError(f"La matricola {matricola} è già di un altro dipendente.")
        altri = Lavoratore.objects.filter(committente_id=lav.committente_id, matricola__iexact=matricola)
        if altri.exclude(pk=lav.pk).exists():
            raise forms.ValidationError(f"La matricola {matricola} è già di un altro lavoratore.")
        return matricola

    def save(self, commit: bool = True) -> Dipendente:
        lav = self.instance.lavoratore
        lav.nome, lav.cognome, lav.matricola = (self.cleaned_data[c] for c in ("nome", "cognome", "matricola"))
        lav.save()  # il segnale aggiorna la matricola del dipendente
        return super().save(commit)

    def clean_codice_fiscale(self) -> str:
        return (self.cleaned_data.get("codice_fiscale") or "").strip().upper()

    def clean_provincia(self) -> str:
        return (self.cleaned_data.get("provincia") or "").strip().upper()

    def clean_iban(self) -> str:
        return (self.cleaned_data.get("iban") or "").replace(" ", "").upper()


class _SceltaLavoratore(forms.Select):
    """Ogni opzione porta nome, cognome e matricola del lavoratore: la pagina li copia nei campi."""

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):  # type: ignore[no-untyped-def]
        opzione = super().create_option(name, value, label, selected, index, subindex, attrs)
        lav = getattr(value, "instance", None)
        if lav is not None:
            opzione["attrs"].update(
                {"data-nome": lav.nome, "data-cognome": lav.cognome, "data-matricola": lav.matricola}
            )
        return opzione


class NuovoDipendenteForm(forms.Form):
    """Un lavoratore esistente diventa dipendente (nome, cognome e matricola vengono da lui), oppure si crea il
    lavoratore insieme al dipendente. Di base si scelgono solo i lavoratori attivi."""

    lavoratore = forms.ModelChoiceField(
        queryset=Lavoratore.objects.none(),
        required=False,
        label="Lavoratore esistente",
        empty_label="— nuovo lavoratore —",
        widget=_SceltaLavoratore,
    )
    non_attivi = forms.BooleanField(required=False, label="Mostra anche i lavoratori non attivi")
    nome = forms.CharField(max_length=60, required=False)
    cognome = forms.CharField(max_length=60, required=False)
    matricola = forms.CharField(max_length=30, required=False)

    committente = forms.ModelChoiceField(
        label="Cliente committente",
        queryset=Lavoratore._meta.get_field("committente").related_model.objects.none(),
        required=False,
        empty_label=None,
        help_text="Del nuovo lavoratore.",
    )

    def __init__(self, *args: Any, non_attivi: bool = False, committenti: list[int] | None = None, **kw: Any) -> None:
        super().__init__(*args, **kw)
        if self.is_bound:
            non_attivi = self.data.get("non_attivi") in ("on", "1", "true")
        self.fields["non_attivi"].initial = non_attivi
        Committente = Lavoratore._meta.get_field("committente").related_model
        clienti = Committente.objects.order_by("nome")
        if committenti is not None:
            clienti = clienti.filter(pk__in=committenti)
        self.fields["committente"].queryset = clienti
        self.mostra_committente = clienti.count() > 1
        if not self.mostra_committente:
            self.fields["committente"].widget = forms.HiddenInput()
            self.fields["committente"].initial = clienti.first()
        qs = Lavoratore.objects.filter(dipendente__isnull=True)
        if committenti is not None:
            qs = qs.filter(committente__in=committenti)
        if not non_attivi:
            qs = qs.filter(attivo=True)
        self.fields["lavoratore"].queryset = qs.order_by("cognome", "nome", "pk")
        self.fields["lavoratore"].label_from_instance = lambda lav: (
            f"{lav.cognome} {lav.nome} – matr. {lav.matricola or '—'}" + ("" if lav.attivo else " (non attivo)")
        )
        _stile(self)

    def clean(self) -> dict[str, Any]:
        d = super().clean()
        lav = d.get("lavoratore")
        if lav is not None:
            # Nome, cognome e matricola sono quelli del lavoratore scelto: quanto scritto nei campi non conta.
            d.update(nome=lav.nome, cognome=lav.cognome, matricola=lav.matricola)
            if not (lav.matricola or "").strip():
                self.add_error(
                    "lavoratore", "Il lavoratore non ha la matricola: aggiungila in Timbrature → Lavoratori."
                )
        else:
            for campo in ("nome", "cognome", "matricola"):
                if not (d.get(campo) or "").strip():
                    self.add_error(campo, "Obbligatorio per un nuovo lavoratore.")
            if d.get("committente") is None:
                if self.fields["committente"].queryset.count() == 1:
                    d["committente"] = self.fields["committente"].queryset.first()
                else:
                    self.add_error("committente", "Scegli il cliente committente del nuovo lavoratore.")
        return d


class CaricaDocumentoForm(forms.Form):
    categoria = forms.ModelChoiceField(queryset=CategoriaDocumento.objects.all(), empty_label=None)
    periodo = forms.CharField(
        required=False, label="Mese di riferimento", widget=forms.TextInput(attrs={"type": "month"})
    )
    titolo = forms.CharField(max_length=150, required=False, help_text="Vuoto: categoria e mese.")
    file = forms.FileField()

    def __init__(self, *args: Any, **kw: Any) -> None:
        super().__init__(*args, **kw)
        _stile(self)

    def clean_periodo(self):  # type: ignore[no-untyped-def]
        import datetime as dt

        v = (self.cleaned_data.get("periodo") or "").strip()
        if not v:
            return None
        try:
            return dt.date(int(v[:4]), int(v[5:7]), 1)
        except (ValueError, IndexError):
            raise forms.ValidationError("Mese non valido (AAAA-MM).") from None


class ScadenzaForm(forms.ModelForm):
    class Meta:
        model = Scadenza
        fields = ["tipo", "descrizione", "data_svolgimento", "data_scadenza", "documento", "note"]
        widgets = {"data_svolgimento": DATA, "data_scadenza": DATA}

    def __init__(self, *args: Any, dipendente: Dipendente | None = None, **kw: Any) -> None:
        super().__init__(*args, **kw)
        self.fields["tipo"].queryset = TipoScadenza.objects.all()
        self.fields["tipo"].empty_label = None
        documenti = dipendente.documenti.filter(ritirato_il=None) if dipendente else self.fields["documento"].queryset
        self.fields["documento"].queryset = documenti.select_related("categoria")
        self.fields["documento"].required = False
        _stile(self)


class EventoForm(forms.ModelForm):
    class Meta:
        model = EventoCalendario
        fields = ["titolo", "tipo", "data", "data_fine", "ora_inizio", "ora_fine", "dipendenti", "descrizione"]
        widgets = {
            "data": DATA,
            "data_fine": DATA,
            "ora_inizio": ORA,
            "ora_fine": ORA,
            "descrizione": forms.Textarea(attrs={"rows": 3}),
            "dipendenti": forms.SelectMultiple(attrs={"size": 6}),
        }

    def __init__(self, *args: Any, dipendenti: Any = None, **kw: Any) -> None:
        super().__init__(*args, **kw)
        scelta = dipendenti if dipendenti is not None else Dipendente.objects.all()
        self.fields["dipendenti"].queryset = (
            scelta.filter(attivo=True).select_related("lavoratore").order_by("lavoratore__cognome", "lavoratore__nome")
        )
        _stile(self)

    def clean(self) -> dict[str, Any]:
        d = super().clean()
        if d.get("data") and d.get("data_fine") and d["data_fine"] < d["data"]:
            self.add_error("data_fine", "La fine è prima dell'inizio.")
        return d


class RichiestaForm(forms.Form):
    """Richiesta dal portale; i controlli per tipo stanno in ``richieste.crea``."""

    tipo = forms.ChoiceField(label="Cosa chiedi", choices=TipoRichiesta.choices)
    dal = forms.DateField(label="Giorno", widget=DATA)
    al = forms.DateField(label="Fino al", required=False, widget=DATA, help_text="Vuoto: un giorno solo.")
    verso = forms.ChoiceField(label="Manca", choices=[("", "—"), *VersoTimbratura.choices], required=False)
    ora = forms.TimeField(label="Ora", required=False, widget=ORA)
    ore = forms.CharField(label="Ore", required=False, max_length=6, help_text="Es. 2:30")
    causale = forms.ModelChoiceField(
        label="Causale", queryset=Causale.objects.none(), required=False, empty_label="— la sceglie l'ufficio —"
    )
    motivazione = forms.CharField(
        label="Motivazione", required=False, max_length=500, widget=forms.Textarea(attrs={"rows": 2})
    )

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["causale"].queryset = Causale.objects.filter(attiva=True)
        _stile(self)


class DecisioneForm(forms.Form):
    causale = forms.ModelChoiceField(label="Causale", queryset=Causale.objects.none(), required=False)
    ore = forms.CharField(label="Ore", required=False, max_length=6)
    risposta = forms.CharField(label="Nota per il dipendente", required=False, max_length=300)

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["causale"].queryset = Causale.objects.filter(attiva=True)
        _stile(self)
