from fastapi import HTTPException, status, Request
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

class BaseAppException(Exception):
    def __init__(self, code: str, message: str, status_code: int = status.HTTP_400_BAD_REQUEST):
        self.code = code
        self.message = message
        self.status_code = status_code

async def app_exception_handler(request: Request, exc: BaseAppException):
    return JSONResponse(
        status_code=exc.status_code,
        content={"code": exc.code, "message": exc.message}
    )

async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    if isinstance(exc.detail, dict) and "code" in exc.detail and "message" in exc.detail:
        return JSONResponse(status_code=exc.status_code, content=exc.detail)
    
    mapping = {
        400: "BAD_REQUEST", 401: "UNAUTHORIZED", 403: "FORBIDDEN",
        404: "NOT_FOUND", 409: "CONFLICT", 422: "VALIDATION_ERROR"
    }
    return JSONResponse(
        status_code=exc.status_code,
        content={"code": mapping.get(exc.status_code, "HTTP_ERROR"), "message": str(exc.detail)}
    )

def texto_validacion(errores) -> str:
    """Errores de Pydantic en una frase legible: 'Datos inválidos: zona_id: Input should be a valid integer'."""
    partes = []
    for e in errores:
        campo = ".".join(str(x) for x in e.get("loc", ()) if x not in ("body", "query", "path", "header"))
        partes.append(f"{campo}: {e.get('msg', 'valor inválido')}" if campo else e.get("msg", "valor inválido"))
    return "Datos inválidos: " + "; ".join(partes) if partes else "Datos inválidos"


async def validation_exception_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"code": "VALIDATION_ERROR", "message": texto_validacion(exc.errors()),
                 "errores": [{"campo": ".".join(str(x) for x in e.get("loc", ())), "mensaje": e.get("msg")}
                             for e in exc.errors()]},
    )

def mensaje_error(exc: Exception, por_defecto: str = "Ocurrió un error, intenta de nuevo") -> str:
    """Texto legible para el usuario final: nunca el diccionario crudo {'code', 'message'}."""
    if isinstance(exc, BaseAppException):
        return exc.message
    detail = getattr(exc, "detail", None)
    if isinstance(detail, dict) and detail.get("message"):
        return str(detail["message"])
    if isinstance(detail, str) and detail:
        return detail
    errors = getattr(exc, "errors", None)
    if callable(errors):
        try:
            msgs = [e.get("msg", "") for e in errors()]
            if msgs:
                return "Datos inválidos: " + "; ".join(m for m in msgs if m)
        except Exception:
            pass
    return por_defecto
