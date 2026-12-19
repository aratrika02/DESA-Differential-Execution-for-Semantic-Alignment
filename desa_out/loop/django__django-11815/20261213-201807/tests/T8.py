from desa_obs import case, observe
from django.conf import settings

settings.configure(
    USE_I18N=True,
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
)
import django
django.setup()
from django.db.migrations.writer import MigrationWriter
from django.utils.translation import gettext_lazy as _

def round_trip():
    source, imports = MigrationWriter.serialize(_('Hello'))
    scope = {}
    exec('\n'.join(sorted(imports)), scope)
    restored = eval(source, scope)
    return {'is_string': isinstance(restored, str), 'text': str(restored)}

case('lazy_string_round_trip', lambda: round_trip())
