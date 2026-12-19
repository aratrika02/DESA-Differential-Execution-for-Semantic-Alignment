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


def remaining_labels_after_delete():
    class Document(models.Model):
        label = models.CharField(max_length=20)

        class Meta:
            app_label = 'adv3_delete'

    class Picking(Document):
        own_id = models.AutoField(primary_key=True)
        document_ptr = models.OneToOneField(
            Document, on_delete=models.CASCADE, parent_link=True, related_name='+',
        )
        origin = models.OneToOneField(
            Document, related_name='picking', on_delete=models.PROTECT,
        )

        class Meta:
            app_label = 'adv3_delete'

    with connection.schema_editor() as schema:
        schema.create_model(Document)
        schema.create_model(Picking)

    Document.objects.create(id=1, label='parent')
    Document.objects.create(id=2, label='origin')
    with connection.cursor() as cursor:
        cursor.execute(
            'INSERT INTO %s (own_id, document_ptr_id, origin_id) VALUES (1, 1, 2)'
            % connection.ops.quote_name(Picking._meta.db_table)
        )
    try:
        picking = Picking.objects.get(own_id=1)
        picking.delete()
    except Exception as exc:
        return 'error:' + type(exc).__name__
    return sorted(Document.objects.values_list('label', flat=True))


case('remaining_labels_after_delete', lambda: remaining_labels_after_delete())
