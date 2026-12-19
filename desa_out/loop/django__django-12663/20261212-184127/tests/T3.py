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
from django.utils.functional import SimpleLazyObject

def matching_group_names():
    owner = User.objects.create_user('owner')
    other = User.objects.create_user('other')
    owner.groups.add(Group.objects.create(name='matching'))
    other.groups.add(Group.objects.create(name='different'))
    lazy_user = SimpleLazyObject(lambda: owner)
    links = User.groups.through.objects.filter(user=lazy_user)
    return list(links.order_by('group__name').values_list('group__name', flat=True))

case('lazy_fk_rows', lambda: matching_group_names())
