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


def ancestor_link():
    class Document(models.Model):
        class Meta:
            app_label = 'reproapp_separate_pk'

    class Picking(Document):
        own_id = models.AutoField(primary_key=True)
        document_ptr = models.OneToOneField(
            Document, on_delete=models.CASCADE, parent_link=True, related_name='+',
        )
        origin = models.OneToOneField(
            Document, related_name='picking', on_delete=models.PROTECT,
        )

        class Meta:
            app_label = 'reproapp_separate_pk'

    observe('child_pk', Picking(own_id=9, document_ptr_id=11, origin_id=22).pk)
    return Picking._meta.get_ancestor_link(Document).name


case('ancestor_link', lambda: ancestor_link())
