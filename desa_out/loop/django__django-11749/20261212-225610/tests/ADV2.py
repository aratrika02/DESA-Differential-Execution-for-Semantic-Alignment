from desa_obs import case, observe
import sys
sys.dont_write_bytecode = True
import io
import contextlib
import django
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[], USE_TZ=False)
django.setup()

from django.core.management import call_command
from django.core.management.base import BaseCommand


class ShopCommand(BaseCommand):
    def add_arguments(self, parser):
        shop = parser.add_mutually_exclusive_group(required=True)
        shop.add_argument('--shop-id', nargs='?', type=int, default=None, dest='shop_id')
        shop.add_argument('--shop', nargs='?', type=str, default=None, dest='shop_name')

    def handle(self, *args, **options):
        self.stdout.write('shop_id=%r' % (options['shop_id'],))


class MsgCommand(ShopCommand):
    missing_args_message = 'need something'


def run(cmd, *args, **kwargs):
    out = io.StringIO()
    call_command(cmd, *args, stdout=out, **kwargs)
    return out.getvalue().rstrip('\n')


def cli_mode(*args, **kwargs):
    cmd = ShopCommand()
    cmd._called_from_command_line = True
    err = io.StringIO()
    try:
        with contextlib.redirect_stderr(err):
            res = run(cmd, *args, **kwargs)
    except SystemExit:
        return 'exit'
    return 'ok ' + res


case('cli_mode_kw', lambda: cli_mode(shop_id=1))
case('cli_mode_string', lambda: cli_mode('--shop-id=2'))
case('missing_msg_kw', lambda: run(MsgCommand(), shop_id=1))
case('missing_msg_none', lambda: run(MsgCommand()))
case('unknown_command', lambda: call_command('no_such_command_xyz'))
