from desa_obs import case, observe

from operator import and_, or_

from django.db.models.expressions import Combinable


def combine(op, message_observation):
    try:
        return op(object(), Combinable())
    except NotImplementedError as exc:
        observe(message_observation, str(exc))
        raise


case('reflected_and', lambda: combine(and_, 'reflected_and_message'))
case('reflected_or', lambda: combine(or_, 'reflected_or_message'))
