from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    USE_TZ=False,
)
django.setup()

from django.db import connection, models


class Question(models.Model):
    text = models.CharField(max_length=50, default='')

    class Meta:
        app_label = 'repro'


class Answer(models.Model):
    question = models.ForeignKey(Question, models.CASCADE)

    class Meta:
        app_label = 'repro'
        order_with_respect_to = 'question'


with connection.schema_editor() as editor:
    editor.create_model(Question)
    editor.create_model(Answer)

q = Question.objects.create()
q2 = Question.objects.create()
answers = [Answer.objects.create(question=q) for _ in range(3)]
other = Answer.objects.create(question=q2)


def do_set_order():
    try:
        q.set_answer_order([answers[2].pk, answers[0].pk, answers[1].pk])
        observe('set_order_raises', False)
    except Exception:
        observe('set_order_raises', True)
    pks = list(q.get_answer_order())
    observe('order_after', [[a.pk for a in answers].index(pk) for pk in pks])


do_set_order()

objs = [Answer(pk=a.pk, _order=i) for i, a in enumerate(answers)]
objs.append(Answer(pk=other.pk, _order=5))
case('filtered_count', lambda: Answer.objects.filter(question=q).bulk_update(objs, ['_order']))
