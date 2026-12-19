from desa_obs import case, observe
import sys
sys.dont_write_bytecode = True
import django
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[], USE_TZ=False)
django.setup()

from django.core.management import call_command
from django.core.management.base import BaseCommand

class Command(BaseCommand):
    def add_arguments(self, parser):
        group = parser.add_mutually_exclusive_group(required=True)
        group.add_argument('--tag', action='append', dest='tags')
        group.add_argument('--all', action='store_true', dest='all_')

    def handle(self, *args, **options):
        self.received = [options['tags'], options['all_']]

def run(**kwargs):
    cmd = Command()
    call_command(cmd, **kwargs)
    return cmd.received

case('flag_keyword', lambda: run(all_=True))
case('repeatable_keyword', lambda: run(tags=['a', 'b']))
