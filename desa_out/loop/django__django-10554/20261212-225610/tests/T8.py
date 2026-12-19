from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(INSTALLED_APPS=[], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, SECRET_KEY='test')
django.setup()
from django.db import DatabaseError, connection, models
from django.db.models import F, IntegerField, Value

class Number(models.Model):
    num = models.IntegerField()

    class Meta:
        app_label = 'queries'

with connection.schema_editor() as editor:
    editor.create_model(Number)
Number.objects.bulk_create([Number(id=i + 1, num=i) for i in range(4)])
left = Number.objects.annotate(annotation=Value(1, IntegerField())).values('annotation', num2=F('num'))
right = Number.objects.values('id', 'num')
qs = left.union(right)

def ordering_error(field):
    try:
        list(qs.order_by(field))
    except DatabaseError as exc:
        return str(exc)
    return ''

case('order_by_selected_alias', lambda: [row['num2'] for row in qs.order_by('num2')])
case('order_by_unselected_id', lambda: ordering_error('id'))
case('order_by_original_num', lambda: ordering_error('num'))
