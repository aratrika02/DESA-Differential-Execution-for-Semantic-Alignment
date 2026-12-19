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

owner = User.objects.create(username='owner')
other = User.objects.create(username='other')
owner.groups.add(Group.objects.create(name='owned'))
other.groups.add(Group.objects.create(name='other_group'))

memberships = User.groups.through.objects.all()

def names(rhs):
    return list(memberships.filter(user=rhs).order_by('group__name').values_list('group__name', flat=True))

case('direct_fk_matches', lambda: [names(SimpleLazyObject(lambda: owner)), names(owner)])
