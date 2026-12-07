from django.apps import AppConfig


class FiscalConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "erp_varejo.modules.fiscal"
    label = "fiscal"
    verbose_name = "Fiscal"
