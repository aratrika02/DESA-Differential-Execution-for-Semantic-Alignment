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

from django.contrib.auth.models import Group, User
from django.db.models import OuterRef, Subquery
from django.utils.functional import SimpleLazyObject

owner = User.objects.create(username='owner')
other = User.objects.create(username='other')
owner.groups.add(Group.objects.create(name='owned'))
other.groups.add(Group.objects.create(name='other_group'))

owners = User.groups.through.objects.filter(group=OuterRef('pk')).values('user')
groups = Group.objects.annotate(owner_user=Subquery(owners))
case('single_subquery_matches', lambda: list(groups.filter(owner_user=SimpleLazyObject(lambda: owner)).order_by('name').values_list('name', flat=True)))
