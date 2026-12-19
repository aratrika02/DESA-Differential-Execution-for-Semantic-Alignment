from desa_obs import case, observe
from django.utils.datastructures import OrderedSet

case('reverse_duplicates', lambda: list(reversed(OrderedSet(['beta', 'alpha', 'gamma', 'beta', 'alpha']))))
