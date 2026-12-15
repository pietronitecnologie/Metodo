from django.apps import AppConfig


class PersonaleConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "metodo.personale"
    verbose_name = "Risorse umane"

    def ready(self) -> None:
        from . import segnali  # noqa: F401
