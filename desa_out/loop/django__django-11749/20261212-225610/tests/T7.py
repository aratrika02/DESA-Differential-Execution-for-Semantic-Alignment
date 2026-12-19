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
        parser.add_argument('-n', '--need-me', required=True)
        parser.add_argument('-t', '--need-me-too', required=True, dest='needme2')

    def handle(self, *args, **options):
        self.received = [options['need_me'], options['needme2']]

def run(*args, **kwargs):
    cmd = Command()
    call_command(cmd, *args, **kwargs)
    return cmd.received

case('required_keywords', lambda: run(need_me='foo', needme2='bar'))
case('required_mixed', lambda: run('--need-me=foo', needme2='bar'))
