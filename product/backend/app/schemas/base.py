from pydantic import BaseModel

class BaseResponse(BaseModel):
    class Config:
        from_attributes = True

class ErrorResponse(BaseModel):
    code: str
    message: str