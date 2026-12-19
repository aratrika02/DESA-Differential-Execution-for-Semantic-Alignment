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
        first = parser.add_subparsers(dest='subcommand_1').add_parser('foo_1')
        second = first.add_subparsers(dest='subcommand_2').add_parser('foo_2')
        second.add_argument('--bar', type=int, required=True)

    def handle(self, *args, **options):
        self.received = [options['subcommand_1'], options['subcommand_2'], options['bar']]

def run():
    cmd = Command()
    call_command(cmd, 'foo_1', 'foo_2', bar=12)
    return cmd.received

case('nested_required_keyword', lambda: run())
