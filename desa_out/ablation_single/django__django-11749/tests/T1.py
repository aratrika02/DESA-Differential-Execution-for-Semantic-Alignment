from desa_obs import case, observe
from io import StringIO
from unittest.mock import patch
import django
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={}, INSTALLED_APPS=[], USE_TZ=False)
django.setup()

from django.core.management import call_command, get_commands
from django.core.management.base import BaseCommand

class Command(BaseCommand):
    def add_arguments(self, parser):
        shop = parser.add_mutually_exclusive_group(required=True)
        shop.add_argument('--shop-id', nargs='?', type=int, default=None, dest='shop_id')
        shop.add_argument('--shop', nargs='?', type=str, default=None, dest='shop_name')

    def handle(self, *args, **options):
        self.stdout.write('shop_id=%r shop_name=%r' % (options['shop_id'], options['shop_name']))

def run(*args, **kwargs):
    out = StringIO()
    call_command('my_command', *args, stdout=out, **kwargs)
    return out.getvalue().rstrip('\n')

with patch.dict(get_commands(), {'my_command': Command()}):
    case('cli_id', lambda: run('--shop-id=1'))
    case('keyword_id', lambda: run(shop_id=1))
