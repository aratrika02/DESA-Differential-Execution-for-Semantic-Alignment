from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    USE_TZ=True,
)
django.setup()

from django.db import models


def pk_and_related_keys():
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

    picking = Picking(document_ptr=Document(id=11), origin=Document(id=22))
    return [picking.pk, picking.document_ptr.pk, picking.origin.pk]


case('pk_and_related_keys', lambda: pk_and_related_keys())
