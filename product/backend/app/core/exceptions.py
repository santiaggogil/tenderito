from fastapi import HTTPException, status
from typing import Any, Optional

class BaseAppException(Exception):
    def __init__(self, code: str, message: str, status_code: int = status.HTTP_400_BAD_REQUEST):
        self.code = code
        self.message = message
        self.status_code = status_code

async def app_exception_handler(request, exc: BaseAppException):
    from fastapi.responses import JSONResponse
    return JSONResponse(
        status_code=exc.status_code,
        content={"code": exc.code, "message": exc.message}
    )

async def validation_exception_handler(request, exc):
    from fastapi.responses import JSONResponse
    from fastapi.exceptions import RequestValidationError
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"code": "VALIDATION_ERROR", "message": exc.errors()}
    )