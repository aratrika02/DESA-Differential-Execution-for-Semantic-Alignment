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


def set_pk_values():
    class Document(models.Model):
        class Meta:
            app_label = 'adv2_setpk'

    class Picking(Document):
        own_id = models.AutoField(primary_key=True)
        document_ptr = models.OneToOneField(
            Document, on_delete=models.CASCADE, parent_link=True, related_name='+',
        )
        origin = models.OneToOneField(
            Document, related_name='picking', on_delete=models.PROTECT,
        )

        class Meta:
            app_label = 'adv2_setpk'

    p = Picking(origin_id=22)
    p.pk = 9
    parents = sorted(m.__name__ for m in Picking._meta.get_parent_list())
    return {'own_id': p.own_id, 'id': p.id, 'parents': parents}


def remaining_labels_after_delete():
    class Document(models.Model):
        label = models.CharField(max_length=20)

        class Meta:
            app_label = 'adv2_delete'

    class Picking(Document):
        own_id = models.AutoField(primary_key=True)
        document_ptr = models.OneToOneField(
            Document, on_delete=models.CASCADE, parent_link=True, related_name='+',
        )
        origin = models.OneToOneField(
            Document, related_name='picking', on_delete=models.PROTECT,
        )

        class Meta:
            app_label = 'adv2_delete'

    with connection.schema_editor() as schema:
        schema.create_model(Document)
        schema.create_model(Picking)

    origin = Document.objects.create(label='origin')
    picking = Picking.objects.create(label='parent', origin=origin)
    picking.delete()
    return sorted(Document.objects.values_list('label', flat=True))


case('set_pk_values', lambda: set_pk_values())
case('remaining_labels_after_delete', lambda: remaining_labels_after_delete())
