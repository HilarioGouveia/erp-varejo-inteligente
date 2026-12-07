def main() -> None:
    import os

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "erp_varejo.config.settings")
    from django.core.management import execute_from_command_line

    execute_from_command_line()
