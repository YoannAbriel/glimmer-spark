from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.conf import settings

settings.configure(INSTALLED_APPS=[])
from django.contrib.contenttypes.management import RenameContentType

apps = MagicMock()
model = apps.get_model.return_value
obj = model.objects.db_manager.return_value.get_by_natural_key.return_value
schema = SimpleNamespace(connection=SimpleNamespace(alias="second"))
management = "django.contrib.contenttypes.management"
allow = patch(management + ".router.allow_migrate_model", return_value=True)
atomic = patch(management + ".transaction.atomic")
with allow, atomic:
    RenameContentType("store", "sku", "item")._rename(apps, schema, "sku", "item")
assert obj.model == "item"
assert obj.save.call_args[1].get("using") == "second"
