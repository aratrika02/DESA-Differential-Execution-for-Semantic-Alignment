import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    USE_TZ=True,
)
django.setup()

from django.core.exceptions import ImproperlyConfigured
from django.db import models


def build_ptr_first():
    """document_ptr (parent_link=True) declared before origin, as in the issue."""
    class Document(models.Model):
        class Meta:
            app_label = 'reproapp_ptr_first'

    class Picking(Document):
        document_ptr = models.OneToOneField(
            Document, on_delete=models.CASCADE, parent_link=True, related_name='+',
        )
        origin = models.OneToOneField(
            Document, related_name='picking', on_delete=models.PROTECT,
        )

        class Meta:
            app_label = 'reproapp_ptr_first'

    return Picking


def build_origin_first():
    """origin declared before document_ptr, the ordering the issue says works."""
    class Document(models.Model):
        class Meta:
            app_label = 'reproapp_origin_first'

    class Picking(Document):
        origin = models.OneToOneField(
            Document, related_name='picking', on_delete=models.PROTECT,
        )
        document_ptr = models.OneToOneField(
            Document, on_delete=models.CASCADE, parent_link=True, related_name='+',
        )

        class Meta:
            app_label = 'reproapp_origin_first'

    return Picking


# The ordering that the issue reports as failing.
try:
    build_ptr_first()
except ImproperlyConfigured as exc:
    print('document_ptr first -> ImproperlyConfigured: %s' % exc)
    ptr_first_error = exc
else:
    print('document_ptr first -> no error')
    ptr_first_error = None

# The ordering that the issue reports as working.
try:
    build_origin_first()
except ImproperlyConfigured as exc:
    print('origin first -> ImproperlyConfigured: %s' % exc)
    origin_first_error = exc
else:
    print('origin first -> no error')
    origin_first_error = None

if ptr_first_error is not None and origin_first_error is None:
    print('BUG_REPRODUCED')
else:
    print('BUG_NOT_REPRODUCED')
