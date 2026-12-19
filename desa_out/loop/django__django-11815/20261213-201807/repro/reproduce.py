"""Reproduce: migrations serialize an Enum default by value instead of by name.

Issue: EnumSerializer writes ``Status('Good')`` (the enum *value*) instead of
``Status['GOOD']`` (the enum *name*).  When the value is a lazy translated
string, the generated migration breaks once the value is translated.
"""
import enum
import types

from django.conf import settings

settings.configure(
    USE_I18N=True,
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
)
import django

django.setup()

from django.db import models
from django.db.migrations.writer import MigrationWriter
from django.utils.translation import gettext_lazy as _


class Status(enum.Enum):
    GOOD = _('Good')  # 'Good' will be translated
    BAD = _('Bad')  # 'Bad' will be translated

    def __str__(self):
        return self.name


field = models.CharField(default=Status.GOOD, max_length=128)
string, imports = MigrationWriter.serialize(field)

print('Serialized field:')
print('    %s' % string)
print('Imports: %s' % sorted(imports))

# What the issue says the generated migration should contain.
expected = "Status['GOOD']"
print('Expected to contain: %s' % expected)

serialized_default = string.split('default=')[1].split(', max_length')[0]
print('Serialized default expression: %s' % serialized_default)

bug_present = expected not in string and "Status('Good')" in string

if bug_present:
    # Show the consequence: the serialized expression is evaluated with the
    # (translated) value, which is no longer a valid member of the enum.
    translated_value = 'Bien'  # what _('Good') becomes in another language
    expression = serialized_default.replace("'Good'", repr(translated_value))
    print('Evaluating %s with the translated value:' % expression)
    fake_module = types.ModuleType('__main__')
    fake_module.Status = Status
    try:
        eval(expression, {'__main__': fake_module})
    except ValueError as exc:
        print('    ValueError: %s' % exc)
    print('BUG: migration serializes the enum value instead of the enum name.')
    print('BUG_REPRODUCED')
else:
    print('BUG_NOT_REPRODUCED')
