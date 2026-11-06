from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from sqlalchemy.dialects.postgresql import dialect

from pycinwa.database import create_database_engine
from pycinwa.database.models import UTCDateTime


def test_database_configuration_has_no_silent_fallback():
    with patch.dict("os.environ", {}, clear=True):
        with pytest.raises(ValueError, match="DATABASE_URL is required"):
            create_database_engine()
    for url in ("sqlite://", "postgresql://localhost/pycinwa"):
        with pytest.raises(ValueError, match="postgresql\\+psycopg"):
            create_database_engine(url)


def test_utc_timestamp_rejects_naive_values_and_normalizes_offsets():
    column_type = UTCDateTime()
    pg_dialect = dialect()
    with pytest.raises(ValueError, match="timezone-aware"):
        column_type.process_bind_param(datetime(2026, 11, 7, 18), pg_dialect)
    local = datetime(2026, 11, 7, 18, tzinfo=timezone(timedelta(hours=1)))
    expected = datetime(2026, 11, 7, 17, tzinfo=timezone.utc)
    assert column_type.process_bind_param(local, pg_dialect) == expected
    assert column_type.process_result_value(local, pg_dialect) == expected
    assert column_type.process_bind_param(None, pg_dialect) is None
