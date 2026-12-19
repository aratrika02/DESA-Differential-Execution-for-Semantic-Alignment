from desa_obs import case, observe
import os
import sys
import tempfile
import textwrap
from io import StringIO

tmp = tempfile.TemporaryDirectory()
root = tmp.name
mig = os.path.join(root, 'sqapp', 'migrations')
os.makedirs(mig)
open(os.path.join(root, 'sqapp', '__init__.py'), 'w').close()
open(os.path.join(mig, '__init__.py'), 'w').close()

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

M_ALTER = '''
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('sqapp', '%s')]
    operations = [
        migrations.AlterField(
            model_name='book',
            name='title',
            field=models.CharField(max_length=%d, null=True),
        ),
    ]
'''

with open(os.path.join(mig, '0001_initial.py'), 'w') as f:
    f.write(M1)
with open(os.path.join(mig, '0002_alter_a.py'), 'w') as f:
    f.write(M_ALTER % ('0001_initial', 128))
with open(os.path.join(mig, '0003_alter_b.py'), 'w') as f:
    f.write(M_ALTER % ('0002_alter_a', 64))

sys.path.insert(0, root)

import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=['sqapp'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    DEFAULT_AUTO_FIELD='django.db.models.AutoField',
)
django.setup()

from django.core.management import call_command


def squash():
    out = StringIO()
    call_command('squashmigrations', 'sqapp', '0002', '0003', interactive=False, stdout=out, stderr=StringIO())
    text = out.getvalue()
    files = [n for n in os.listdir(mig) if 'squashed' in n and n.endswith('.py')]
    content = ''
    for n in files:
        with open(os.path.join(mig, n)) as fh:
            content += fh.read()
    observe('squashed_file_count', len(files))
    observe('alter_count', content.count('migrations.AlterField('))
    observe('has_old_value', 'max_length=128' in content)
    observe('has_new_value', 'max_length=64' in content)
    observe('no_optimizations_msg', 'No optimizations possible' in text)
    return True


case('squash', squash)
tmp.cleanup()
