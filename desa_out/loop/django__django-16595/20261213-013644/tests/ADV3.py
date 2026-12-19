from desa_obs import case, observe
import os
import sys
import tempfile
from io import StringIO

tmp = tempfile.TemporaryDirectory()
root = tmp.name
app = os.path.join(root, 'mkapp')
mig = os.path.join(app, 'migrations')
os.makedirs(mig)
open(os.path.join(app, '__init__.py'), 'w').close()
open(os.path.join(mig, '__init__.py'), 'w').close()

MODELS = '''
from django.db import models


class Book(models.Model):
    id = models.AutoField(primary_key=True)
    title = models.CharField(max_length=64, null=True)

    class Meta:
        app_label = 'mkapp'
'''

M1 = '''
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = []
    operations = [
        migrations.CreateModel(
            name='Book',
            fields=[
                ('id', models.AutoField(primary_key=True, serialize=False)),
                ('title', models.CharField(max_length=256, null=True)),
            ],
        ),
    ]
'''

M2 = '''
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('mkapp', '0001_initial')]
    operations = [
        migrations.AlterField(
            model_name='book',
            name='title',
            field=models.CharField(max_length=128, null=True),
        ),
    ]
'''

with open(os.path.join(app, 'models.py'), 'w') as f:
    f.write(MODELS)
with open(os.path.join(mig, '0001_initial.py'), 'w') as f:
    f.write(M1)
with open(os.path.join(mig, '0002_alter_book_title.py'), 'w') as f:
    f.write(M2)

sys.path.insert(0, root)

import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=['mkapp'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    DEFAULT_AUTO_FIELD='django.db.models.AutoField',
)
django.setup()

from django.core.management import call_command


def update():
    call_command('makemigrations', 'mkapp', update=True, interactive=False, stdout=StringIO(), stderr=StringIO())
    content = ''
    for n in sorted(os.listdir(mig)):
        if n.endswith('.py') and n not in ('__init__.py', '0001_initial.py'):
            with open(os.path.join(mig, n)) as fh:
                content += fh.read()
    observe('alter_count', content.count('migrations.AlterField('))
    observe('has_old_value', 'max_length=128' in content)
    observe('has_new_value', 'max_length=64' in content)
    return True


case('update', update)
tmp.cleanup()
