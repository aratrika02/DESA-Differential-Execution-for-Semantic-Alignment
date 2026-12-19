from desa_obs import case, observe
from django.utils.datastructures import OrderedSet


def consume_iterator():
    iterator = reversed(OrderedSet([5, 3, 8]))
    return [next(iterator), list(iterator)]


case('consume_iterator', lambda: consume_iterator())
