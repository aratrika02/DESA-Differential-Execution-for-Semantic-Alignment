from desa_obs import case, observe
from django.utils.datastructures import OrderedSet


def edit_set():
    items = OrderedSet()
    observe('empty_state', [len(items), bool(items)])
    items.add(1)
    items.add(2)
    items.remove(2)
    items.discard(3)
    return [len(items), bool(items), 1 in items, 2 in items]


case('edited_state', lambda: edit_set())
