from desa_obs import case, observe
from django.utils.datastructures import OrderedSet

case('reverse', lambda: list(reversed(OrderedSet([1, 2, 3]))))
