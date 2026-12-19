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

from django.contrib.auth.models import User
from django.db.models import Subquery

for username in ('team_a', 'team_b', 'outsider'):
    User.objects.create_user(username)

def usernames(**lookup):
    return list(User.objects.filter(**lookup).order_by('username').values_list('username', flat=True))

case('in_subquery_rows', lambda: usernames(pk__in=Subquery(User.objects.filter(username__startswith='team_').values('pk'))))
case('exact_subquery_rows', lambda: usernames(pk=Subquery(User.objects.filter(username='team_b').values('pk'))))
