from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _bootstrap(sender, using="default", **kwargs):
    from .bootstrap import ensure_reference_data

    ensure_reference_data(using=using)


class WmsConfig(AppConfig):
    name = "wms"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        post_migrate.connect(_bootstrap, sender=self)
