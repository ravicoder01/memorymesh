import re 
import uuid
from datetime import datetime,timezone
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, field_validator, model_validator

def now_utc() -> datetime:
    return datetime.now(timezone.utc)

def normalize_key(text: str) -> str:
    text= text.strip().lower()
    text= re.sub(r"[^a-z0-9]+", "_", text)
    return text.strip("_")



class FactStatus(str, Enum):
    CURRENT= "current"
    HISTORICAL= "historical"
    REJECTED= "rejected"

class SourceType(str,Enum):
    USER= "user"
    DEPLOY_LOG = "deploy_log"
    MONITORING= "monitoring"
    DOCUMENT= "document"
    UNKNOWN= "unknown"

class Decision(str, Enum):
    REPLACE= "replace"
    MODIFY= "modify"
    COEXIST="coexist"
    REJECT= "reject"



SOURCE_TRUST= {
    SourceType.DEPLOY_LOG: 0.95,
    SourceType.MONITORING: 0.90,
    SourceType.USER: 0.75,
    SourceType.UNKNOWN: 0.30,
    SourceType.DOCUMENT:0.60,
}



# MAIN MODEL

class Fact(BaseModel):
    fact_id: str = Field(default_factory= lambda: uuid.uuid4().hex[:12])
    subject: str
    attribute: str
    value: str
    context: Optional[str]= None
    valid_from: datetime= Field(default_factory=now_utc)
    valid_to: Optional[datetime]=None
    status: FactStatus= FactStatus.CURRENT
    source: SourceType= SourceType.UNKNOWN
    source_detail: Optional[str]= None
    confidence: float= Field(default=0.5, ge=0.0, le=1.0)


    @field_validator("subject", "attribute")
    @classmethod
    def clean_keys(cls, v:str) -> str:
        key= normalize_key(v)
        if not key:
            raise ValueError("subject/attribute can't be empty")
        return key

    @field_validator("value")
    @classmethod
    def clean_value(cls, v:str) -> str:
        v= v.strip()
        if not v:
            raise ValueError("value can't be empty")
        return v

    @field_validator("context")
    @classmethod
    def clean_context(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        return normalize_key(v) or None

    @model_validator(mode="after")
    def check_dates(self) -> "Fact":
        if self.valid_to is not None and self.valid_to < self.valid_from:
            raise ValueError("valid_to can not be before valid_from")
        if self.status == FactStatus.CURRENT and self.valid_to is not None:
            raise ValueError("valid_to of current fact should None")
        return self


    @property
    def key(self) -> tuple:
        return (self.subject, self.attribute, self.context)


class ConflictCase(BaseModel):
    """test case: old memory + new memory -> finding out a right decision"""

    case_id: str
    description: str
    existing_facts: list[Fact]
    new_message: str
    new_message_source: SourceType
    new_message_time: datetime
    expected_fact: Fact
    expected_decision: Decision
    expected_current_values: list[str]

    @model_validator(mode="after")
    def check_case_id(self) -> "ConflictCase":
        if not self.case_id.startswith(self.expected_decision.value):
            raise ValueError(F"{self.case_id}: case_id '{self.expected_decision.value}_' should be starting point")
        return self

class DecisionEvent(BaseModel):
    """A record of one decision, for the audit trail."""

    event_id: str = Field(default_factory= lambda: uuid.uuid4().hex[:12])
    time : datetime = Field(default_factory=now_utc)
    message: str
    source: SourceType
    decision: Decision
    reason: str
    method: str = Field(..., description="'rule' or 'llm_judge'")
    new_fact_id: Optional[str] = None
    old_fact_ids: list[str] = Field(default_factory=list) 

class Decision(str,Enum):
    ADD = "add"
    REPLACE = "replace"
    MODIFY = "modify"
    COEXIST = "coexist"
    REJECT = "reject"

    