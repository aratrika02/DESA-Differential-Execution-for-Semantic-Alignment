from desa_obs import case, observe
from django.utils.datastructures import OrderedSet

case('reverse_empty', lambda: list(reversed(OrderedSet())))
case('reverse_singleton', lambda: list(reversed(OrderedSet([7]))))
