from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(INSTALLED_APPS=[], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, SECRET_KEY='test')
django.setup()
from django.db import connection, models
from django.db.models import F

class Dimension(models.Model):
    name = models.CharField(max_length=30)
    order = models.IntegerField()

    class Meta:
        app_label = 'dimensions'

with connection.schema_editor() as editor:
    editor.create_model(Dimension)
Dimension.objects.bulk_create([Dimension(pk=pk, name=name, order=order) for pk, name, order in [(10, 'a', 30), (11, 'b', 10), (16, 'c', 40), (17, 'd', 20)]])
D = Dimension.objects
diff = D.filter(pk__in=[10, 11, 16]).difference(D.filter(pk=16)).order_by(F('order').desc())
inter = D.filter(pk__in=[10, 11, 16]).intersection(D.filter(pk__in=[11, 16, 17])).order_by(F('order').desc())
case('diff_pks', lambda: sorted(diff.values_list('pk', flat=True)))
case('inter_dicts', lambda: sorted(inter.values('pk'), key=lambda d: d['pk']))
case('parent_inter', lambda: [o.pk for o in inter])
case('parent_diff_after', lambda: [o.pk for o in diff])
