from django.contrib.auth.validators import (
    ASCIIUsernameValidator,
    UnicodeUsernameValidator,
)
from django.core.exceptions import ValidationError

for validator in (ASCIIUsernameValidator(), UnicodeUsernameValidator()):
    validator("name-9")
    try:
        validator("name-9\n")
    except ValidationError:
        continue
    raise AssertionError("A trailing newline was accepted")
