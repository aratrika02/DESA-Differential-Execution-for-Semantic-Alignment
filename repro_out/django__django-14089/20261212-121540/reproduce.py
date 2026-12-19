from django.utils.datastructures import OrderedSet

s = OrderedSet([1, 2, 3])
print("OrderedSet contents:", list(s))
try:
    result = list(reversed(s))
except TypeError as exc:
    print("TypeError:", exc)
    print("BUG_REPRODUCED")
else:
    print("reversed(OrderedSet) ->", result)
    print("BUG_NOT_REPRODUCED")
