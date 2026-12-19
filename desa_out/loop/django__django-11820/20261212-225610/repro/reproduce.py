import os
import sys
import types

import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=[],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    USE_TZ=True,
)
django.setup()

# Register a fake app module so that isolate_apps('test_app') can import it.
test_app = types.ModuleType('test_app')
test_app.__path__ = [os.path.dirname(os.path.abspath(__file__))]
sys.modules['test_app'] = test_app

from django.db import models
from django.test.utils import isolate_apps

EXPECTED_MSG = (
    "'ordering' refers to the nonexistent field, related field, or lookup "
    "'option__pk'."
)

with isolate_apps('test_app'):
    class Parent(models.Model):
        class Meta:
            app_label = 'test_app'

    class SomeModel(models.Model):
        option = models.ForeignKey(Parent, models.CASCADE)

        class Meta:
            app_label = 'test_app'
            ordering = ('option__pk',)

    # Sanity check: ordering on the local 'pk' alias is accepted.
    class LocalPkModel(models.Model):
        class Meta:
            app_label = 'test_app'
            ordering = ('pk',)

    local_pk_errors = LocalPkModel.check()
    print("LocalPkModel.check() (ordering = ('pk',)) returned %d error(s)"
          % len(local_pk_errors))
    for error in local_pk_errors:
        print('  %s: %s' % (error.id, error.msg))

    errors = SomeModel.check()

print("SomeModel.check() (ordering = ('option__pk',)) returned %d error(s):"
      % len(errors))
for error in errors:
    print('  %s: %s' % (error.id, error.msg))

e015 = [e for e in errors if e.id == 'models.E015']
if e015 and e015[0].msg == EXPECTED_MSG:
    print('BUG_REPRODUCED')
else:
    print('BUG_NOT_REPRODUCED')
