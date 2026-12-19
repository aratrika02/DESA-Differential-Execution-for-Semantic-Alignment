from desa_obs import case, observe
from django.utils.datastructures import OrderedSet


def traverse():
    items = OrderedSet([4, 9, 2, 9])
    try:
        return list(reversed(items))
    finally:
        observe('forward_after_reverse', list(items))


case('reverse_attempt', lambda: traverse())
