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
from django.db.models import OuterRef, Q, Subquery
from django.utils.functional import SimpleLazyObject

B = User.groups.through
C = User.user_permissions.through
owner = User.objects.create_user('owner')
other = User.objects.create_user('other')
owner.groups.add(Group.objects.create(name='linked'))
Group.objects.create(name='unlinked')
owner.user_permissions.add(Permission.objects.get(content_type__app_label='auth', content_type__model='user', codename='add_user'))

def annotated():
    owner_user = (
        B.objects.filter(group=OuterRef('pk'))
        .annotate(owner_user=Subquery(C.objects.values('user')))
        .values('owner_user')
    )
    return Group.objects.annotate(owner_user=Subquery(owner_user))

def names(qs):
    return list(qs.order_by('name').values_list('name', flat=True))

def or_rows(user):
    lazy = SimpleLazyObject(lambda: user)
    return names(annotated().filter(Q(owner_user=lazy) | Q(name='unlinked')))

def negated_rows(user):
    lazy = SimpleLazyObject(lambda: user)
    return names(annotated().filter(~Q(owner_user=lazy)))

case('or_owner_rows', lambda: or_rows(owner))
case('or_other_rows', lambda: or_rows(other))
case('negated_other_rows', lambda: negated_rows(other))
