from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(INSTALLED_APPS=[], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, SECRET_KEY='test')
django.setup()
from django.db import connection, models

class Dimension(models.Model):
    name = models.CharField(max_length=30)
    order = models.IntegerField()

    class Meta:
        app_label = 'dimensions'

with connection.schema_editor() as editor:
    editor.create_model(Dimension)
Dimension.objects.bulk_create([Dimension(pk=pk, name=name, order=order) for pk, name, order in [(10, 'boeksoort', 30), (11, 'grootboek', 10), (16, 'kenteken', 40), (17, 'activa', 20)]])
qs = Dimension.objects.filter(pk__in=[10, 11]).union(Dimension.objects.filter(pk__in=[16, 17])).order_by('order')
case('parent_before', lambda: [obj.pk for obj in qs[:5]])
case('unordered_projection', lambda: sorted(qs.order_by().values_list('pk', flat=True)))
case('parent_after', lambda: [obj.pk for obj in qs[:5]])
