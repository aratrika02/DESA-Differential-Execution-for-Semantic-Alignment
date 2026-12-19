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

B = User.groups.through
owner = User.objects.create_user('owner')
other = User.objects.create_user('other')
owner.groups.add(Group.objects.create(name='linked'))
other.groups.add(Group.objects.create(name='other_group'))
Group.objects.create(name='unlinked')

def names(value):
    sub = B.objects.filter(group=OuterRef('pk')).values('user')[:1]
    qs = Group.objects.annotate(owner_user=Subquery(sub)).filter(owner_user=value)
    return list(qs.order_by('name').values_list('name', flat=True))

case('lazy_match_rows', lambda: names(SimpleLazyObject(lambda: owner)))
case('lazy_other_rows', lambda: names(SimpleLazyObject(lambda: other)))
case('real_match_rows', lambda: names(owner))
