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


def set_pk_result():
    class Document(models.Model):
        class Meta:
            app_label = 'reproapp_setpk'

    class Picking(Document):
        document_ptr = models.OneToOneField(
            Document, on_delete=models.CASCADE, parent_link=True, related_name='+',
        )
        origin = models.OneToOneField(
            Document, related_name='picking', on_delete=models.PROTECT,
        )

        class Meta:
            app_label = 'reproapp_setpk'

    p = Picking(origin_id=22)
    p.pk = 5
    parents = sorted(m.__name__ for m in Picking._meta.get_parent_list())
    return {'ptr': p.document_ptr_id, 'origin': p.origin_id, 'pk': p.pk, 'parents': parents}


case('set_pk_result', lambda: set_pk_result())
