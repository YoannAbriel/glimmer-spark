from types import SimpleNamespace

from django.forms.models import model_to_dict

field = SimpleNamespace(name="price", editable=True, value_from_object=lambda obj: 42)
obj = SimpleNamespace(
    _meta=SimpleNamespace(concrete_fields=[field], private_fields=[], many_to_many=[])
)
assert model_to_dict(obj) == {"price": 42}
assert model_to_dict(obj, fields=[]) == {}
