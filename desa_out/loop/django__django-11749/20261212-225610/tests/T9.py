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
        shop = parser.add_mutually_exclusive_group(required=True)
        shop.add_argument('--shop-id', nargs='?', type=int, default=None, dest='shop_id')
        shop.add_argument('--shop', nargs='?', type=str, default=None, dest='shop_name')

    def handle(self, *args, **options):
        pass

case('unknown_with_cli_selection', lambda: call_command(Command(), '--shop-id=1', bogus=2))
case('unknown_with_keyword_selection', lambda: call_command(Command(), shop_id=1, bogus=2))
