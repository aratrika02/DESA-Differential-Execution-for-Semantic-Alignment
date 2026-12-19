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

# The migrated auth tables supply the same Group <- B and C -> User shape.
B = User.groups.through
C = User.user_permissions.through
owner = User.objects.create_user('owner')
other = User.objects.create_user('other')
linked = Group.objects.create(name='linked')
Group.objects.create(name='unlinked')
other.groups.add(linked)
owner.user_permissions.add(Permission.objects.get(content_type__app_label='auth', content_type__model='user', codename='add_user'))

def group_names(user):
    owner_user = (
        B.objects.filter(group=OuterRef('pk'))
        .annotate(owner_user=Subquery(C.objects.values('user')))
        .values('owner_user')
    )
    groups = Group.objects.annotate(owner_user=Subquery(owner_user))
    return list(groups.filter(owner_user=SimpleLazyObject(lambda: user)).order_by('name').values_list('name', flat=True))

case('matching_user_rows', lambda: group_names(owner))
case('different_user_rows', lambda: group_names(other))
