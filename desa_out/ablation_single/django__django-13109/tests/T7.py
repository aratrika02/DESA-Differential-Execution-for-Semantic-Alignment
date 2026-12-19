from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    USE_TZ=True,
)
django.setup()

from django.db import connection, models

class FastCarManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(top_speed__gt=150)

class Car(models.Model):
    top_speed = models.IntegerField()
    cars = models.Manager()
    fast_cars = FastCarManager()

    class Meta:
        app_label = 'contenttypes'
        default_manager_name = 'cars'
        base_manager_name = 'fast_cars'

class FavoriteCar(models.Model):
    car = models.ForeignKey(Car, on_delete=models.CASCADE)

    class Meta:
        app_label = 'contenttypes'

with connection.schema_editor() as editor:
    editor.create_model(Car)
    editor.create_model(FavoriteCar)
Car.cars.create(id=1, top_speed=100)
Car.cars.create(id=2, top_speed=200)
field = FavoriteCar._meta.get_field('car')
case('default_only_car', lambda: field.validate(1, FavoriteCar(car_id=1)))
case('car_in_both_managers', lambda: field.validate(2, FavoriteCar(car_id=2)))
