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
from django.db import models
from django.db.models import OuterRef, Subquery
from django.utils.functional import SimpleLazyObject

class A(models.Model):
    class Meta:
        app_label = 'auth'

class B(models.Model):
    a = models.ForeignKey(A, on_delete=models.CASCADE)

    class Meta:
        app_label = 'auth'

class C(models.Model):
    owner = models.ForeignKey(User, on_delete=models.CASCADE)

    class Meta:
        app_label = 'auth'

def construct_filter():
    owner_user = (
        B.objects.filter(a=OuterRef('pk'))
        .annotate(owner_user=Subquery(C.objects.values('owner')))
        .values('owner_user')
    )
    user = SimpleLazyObject(lambda: User.objects.create_user('testuser'))
    return A.objects.annotate(owner_user=Subquery(owner_user)).filter(owner_user=user)

case('construct_filter', lambda: construct_filter())
