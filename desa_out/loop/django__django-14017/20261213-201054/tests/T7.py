from desa_obs import case, observe

from operator import and_, or_

from django.db.models import Q


def combine(op, message_observation):
    obj = object()
    try:
        return op(Q(x=1), obj)
    except TypeError as exc:
        observe(message_observation, str(obj) in str(exc))
        raise TypeError from None


case('q_and_object', lambda: combine(and_, 'and_error_mentions_operand'))
case('q_or_object', lambda: combine(or_, 'or_error_mentions_operand'))
