import pytest

from studio.version import parse_version


@pytest.mark.parametrize("value", ["1.0.0", "0.1.12", "65535.0.1"])
def test_valid_version(value):
    assert parse_version(value) == value


@pytest.mark.parametrize("value", ["v1.0.0", "1.0", "1.0.0.0", "01.2.3", "1.65536.0", "1.-1.0"])
def test_bad_version(value):
    with pytest.raises(ValueError):
        parse_version(value)
