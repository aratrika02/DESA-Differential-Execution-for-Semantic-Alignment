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

from django.contrib.auth.models import Group, Permission, User
from django.db.models import OuterRef, Subquery
from django.utils.functional import SimpleLazyObject

owner = User.objects.create(username='owner')
other = User.objects.create(username='other')
linked = Group.objects.create(name='linked')
Group.objects.create(name='unlinked')
owner.groups.add(linked)
owner.user_permissions.add(Permission.objects.get(content_type__app_label='auth', codename='add_group'))

memberships = User.groups.through.objects.filter(group=OuterRef('pk'))
grants = User.user_permissions.through.objects.values('user')
owners = memberships.annotate(owner_user=Subquery(grants)).values('owner_user')
groups = Group.objects.annotate(owner_user=Subquery(owners))

def names(rhs):
    return list(groups.filter(owner_user=rhs).order_by('name').values_list('name', flat=True))

case('nested_matches', lambda: [names(SimpleLazyObject(lambda: owner)), names(SimpleLazyObject(lambda: other))])
