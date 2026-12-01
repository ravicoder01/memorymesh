import pytest
from pydantic import ValidationError

from src.schema import Fact, FactStatus, SourceType

def test_keys_are_normalized():
    fact= Fact(subject=" Server A", attribute="Python Version", value="3.12")
    assert fact.subject == "server_a"
    assert fact.attribute == "python_version"

def test_default_status_is_current():
    fact = Fact(subject= "Server A", attribute="os", value="ubuntu 24.04")
    assert fact.status == FactStatus.CURRENT
    assert fact.valid_to is None

def test_confidence_must_be_between_0_and_1():
    with pytest.raises(ValidationError):
        Fact(subject="server_a", attribute="os", value="ubuntu",confidence=1.5)

def test_empty_value_rejected():
    with pytest.raises(ValidationError):
        Fact(subject="Server A", attribute="os",value="  ")

def test_same_key_for_same_thing():
    a= Fact(subject="Server A", attribute="python_version", value="3.10")
    b= Fact(subject="Server_a", attribute="python_version", value="3.12", source= SourceType.DEPLOY_LOG)
    assert a.key == b.key