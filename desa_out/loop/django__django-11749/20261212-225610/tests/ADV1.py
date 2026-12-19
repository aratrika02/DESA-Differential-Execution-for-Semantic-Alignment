from desa_obs import case, observe
import sys
sys.dont_write_bytecode = True
from io import StringIO
import django
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[], USE_TZ=False)
django.setup()

from django.core.management import call_command, get_commands
from django.core.management.base import BaseCommand


class ShopCommand(BaseCommand):
    def add_arguments(self, parser):
        shop = parser.add_mutually_exclusive_group(required=True)
        shop.add_argument('--shop-id', nargs='?', type=int, default=None, dest='shop_id')
        shop.add_argument('--shop', nargs='?', type=str, default=None, dest='shop_name')

    def handle(self, *args, **options):
        self.stdout.write('shop_id=%r shop_name=%r' % (options['shop_id'], options['shop_name']))


get_commands()['shopcmd'] = ShopCommand()


def run(*args, **kwargs):
    out = StringIO()
    call_command('shopcmd', *args, stdout=out, **kwargs)
    return out.getvalue().rstrip('\n')


def show():
    out = StringIO()
    call_command('showmigrations', format='plan', stdout=out, verbosity=0)
    return 'ok'


case('named_cli', lambda: run('--shop-id=1'))
case('named_shop_id_kw', lambda: run(shop_id=1))
case('named_shop_name_kw', lambda: run(shop_name='foo'))
case('named_no_member', lambda: run())
case('showmigrations_plan_kw', show)
