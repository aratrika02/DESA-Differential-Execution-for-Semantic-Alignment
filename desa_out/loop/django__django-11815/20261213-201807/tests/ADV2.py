from desa_obs import case, observe
import enum
from django.conf import settings

settings.configure(
    USE_I18N=True,
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
)
import django
django.setup()
from django.db.migrations.writer import MigrationWriter
from django.utils.deconstruct import deconstructible
from django.utils.functional import SimpleLazyObject


class Color(enum.Enum):
    RED_MEMBER = 'r-value'
    BLUE_MEMBER = 'b-value'


@deconstructible
class Widget:
    def __init__(self, first, color=None):
        self.first = first
        self.color = color


def src(value):
    return MigrationWriter.serialize(value)[0]


def rt_lazy():
    source, imports = MigrationWriter.serialize(SimpleLazyObject(lambda: Color.RED_MEMBER))
    scope = {}
    exec('\n'.join(sorted(imports)), scope)
    return eval(source, scope) is Color.RED_MEMBER


case('deconstructible_source', lambda: src(Widget(Color.BLUE_MEMBER, color=Color.RED_MEMBER)))
case('lazy_source', lambda: src(SimpleLazyObject(lambda: Color.RED_MEMBER)))
case('lazy_round_trip', rt_lazy)
