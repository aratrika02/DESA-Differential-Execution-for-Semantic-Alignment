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
q1 = D.filter(pk__in=[10, 11]).annotate(rank=F('order'))
q2 = D.filter(pk__in=[16, 17]).annotate(rank=F('order'))
asc = q1.union(q2).order_by('rank')
desc = q1.union(q2).order_by('-rank')
case('flat_pks_masked_annotation', lambda: sorted(asc.values_list('pk', flat=True)))
case('dicts_masked_annotation_desc', lambda: sorted(desc.values('pk'), key=lambda d: d['pk']))
case('parent_annotated', lambda: [o.pk for o in asc])
case('projection_including_annotation', lambda: [list(r) for r in asc.values_list('pk', 'rank')])
