from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    USE_TZ=False,
)
django.setup()

from django.db import connection, models

class Parent(models.Model):
    class Meta:
        app_label = 'repro'

class Child(models.Model):
    parent = models.ForeignKey(Parent, on_delete=models.CASCADE)
    name = models.CharField(max_length=100)

    class Meta:
        app_label = 'repro'
        order_with_respect_to = 'parent'

with connection.schema_editor() as editor:
    editor.create_model(Parent)
    editor.create_model(Child)

parent = Parent.objects.create()
first = Child.objects.create(parent=parent, name='first')
second = Child.objects.create(parent=parent, name='second')

case('reorder', lambda: parent.set_child_order([second.pk, first.pk]))
case('child_order', lambda: list(Child.objects.filter(parent=parent).values_list('name', flat=True)))
