from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    USE_TZ=True,
)
django.setup()

from django.db import connection, models


def joined_labels():
    class Document(models.Model):
        label = models.CharField(max_length=20)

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

    with connection.schema_editor() as schema:
        schema.create_model(Document)
        schema.create_model(Picking)

    origin = Document.objects.create(label='origin')
    picking = Picking.objects.create(label='parent', origin=origin)
    return list(Picking.objects.values_list('label', 'origin__label').get(pk=picking.pk))


case('joined_labels', lambda: joined_labels())
