from desa_obs import case, observe

from django.db.models import Q

case('empty_and_q', lambda: (Q() & Q(x=1)) == Q(x=1))
case('q_and_empty', lambda: (Q(x=1) & Q()) == Q(x=1))
case('empty_and_empty', lambda: (Q() & Q()) == Q())
case('empty_or_q', lambda: (Q() | Q(x=1)) == Q(x=1))
case('q_or_empty', lambda: (Q(x=1) | Q()) == Q(x=1))
case('empty_or_empty', lambda: (Q() | Q()) == Q())
