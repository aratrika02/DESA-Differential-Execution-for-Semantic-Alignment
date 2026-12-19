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
linked = Group.objects.create(name='linked')
Group.objects.create(name='unlinked')
owner.groups.add(linked)
owner.user_permissions.add(Permission.objects.get(content_type__app_label='auth', codename='add_group'))

memberships = User.groups.through.objects.filter(group=OuterRef('pk'))
grant_model = User.user_permissions.through
owners = memberships.annotate(owner_user=Subquery(grant_model.objects.values('user'))).values('owner_user')
user_fk = grant_model._meta.get_field('user')
groups = Group.objects.annotate(owner_user=Subquery(owners, output_field=user_fk))
case('explicit_fk_matches', lambda: list(groups.filter(owner_user=SimpleLazyObject(lambda: owner)).order_by('name').values_list('name', flat=True)))
