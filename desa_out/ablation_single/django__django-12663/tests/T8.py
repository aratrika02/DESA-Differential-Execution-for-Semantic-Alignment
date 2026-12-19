from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    USE_TZ=True,
)
django.setup()

from django.core.management import call_command
call_command('migrate', run_syncdb=True, verbosity=0, interactive=False)

from django.contrib.auth.models import Group
from django.db.models import Subquery

for name in ['small-a', 'large', 'small-b']:
    Group.objects.create(name=name)

small = Group.objects.filter(name__startswith='small-').values('pk')
groups = Group.objects.order_by('name')
case('rhs_in', lambda: list(groups.filter(pk__in=Subquery(small)).values_list('name', flat=True)))
case('rhs_exact', lambda: list(groups.filter(pk=Subquery(small.filter(name='small-a'))).values_list('name', flat=True)))
