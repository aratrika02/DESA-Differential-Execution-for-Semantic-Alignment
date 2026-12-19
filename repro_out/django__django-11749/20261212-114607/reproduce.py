import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={},
    INSTALLED_APPS=[],
    USE_TZ=False,
)
django.setup()

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    def add_arguments(self, parser):
        shop = parser.add_mutually_exclusive_group(required=True)
        shop.add_argument('--shop-id', nargs='?', type=int, default=None, dest='shop_id')
        shop.add_argument('--shop', nargs='?', type=str, default=None, dest='shop_name')

    def handle(self, *args, **options):
        self.stdout.write('shop_id=%r shop_name=%r' % (options['shop_id'], options['shop_name']))


# Sanity check: passing the option on the command line works.
print('--- call_command with "--shop-id=1" ---')
call_command(Command(), '--shop-id=1')

print('--- call_command with shop_id=1 ---')
try:
    call_command(Command(), shop_id=1)
except CommandError as exc:
    print('CommandError: %s' % exc)
    print('BUG_REPRODUCED')
else:
    print('BUG_NOT_REPRODUCED')
