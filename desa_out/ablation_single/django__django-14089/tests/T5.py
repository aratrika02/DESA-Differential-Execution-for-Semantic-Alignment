from desa_obs import case, observe
import sys
sys.dont_write_bytecode = True

from django.utils.datastructures import OrderedSet


def consume(items):
    first = reversed(items)
    second = reversed(items)
    return {
        'first_item': next(first),
        'second_pass': list(second),
        'first_remainder': list(first),
        'forward': list(items),
    }


case('iterator_use', lambda: consume(OrderedSet(['c', 'a', 'b'])))
