from decimal import Decimal
from pydantic import BaseModel, Field, ConfigDict


class Layer(BaseModel):
    model_config = ConfigDict(extra='forbid',allow_inf_nan=False)
    depth: Decimal = Field(gt=0,decimal_places=2)
    thickness: Decimal = Field(gt=0,decimal_places=2)


