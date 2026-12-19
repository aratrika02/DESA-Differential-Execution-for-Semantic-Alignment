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


def picking_pk():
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

    return Picking(document_ptr_id=11, origin_id=22).pk


case('picking_pk', lambda: picking_pk())
