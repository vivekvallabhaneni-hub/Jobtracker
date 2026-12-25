"""Port of CompanyServiceTest.java (+ find_or_create against the database)."""
import uuid

import pytest

from app import companies
from app.db import session_scope
from app.errors import ApiError


def test_normalizes_legal_suffixes_case_and_punctuation():
    assert companies.normalize("Zoho Corporation Pvt. Ltd.") == "zoho"
    assert companies.normalize("  GOOGLE, LLC ") == "google"
    assert companies.normalize("Société Générale") == "societe generale"
    assert companies.normalize("The Company") == "the"
    assert companies.normalize("Inc") == "inc"


def test_find_or_create_shares_one_row_per_normalized_name(client):
    base = f"Fixture {uuid.uuid4().hex[:8]}"
    with session_scope() as db:
        a = companies.find_or_create(db, f"  {base}   Pvt. Ltd. ")
        b = companies.find_or_create(db, base.upper())
        assert a.id == b.id
        assert a.name == f"{base} Pvt. Ltd."
        with pytest.raises(ApiError) as e:
            companies.find_or_create(db, " ,. ")
        assert e.value.code == "INVALID_COMPANY"
