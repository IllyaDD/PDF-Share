from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class BookLibraryConfig(AppConfig):
    name = 'book_library'
    verbose_name = _("Бібліотека")

    def ready(self):
        from . import signals  # noqa: F401 — реєструє receiver-и
