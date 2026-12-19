import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def _err(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


def install(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api(request: Request, e: ApiError):
        if e.status >= 500:
            logging.getLogger("app").warning("%s %s -> %s %s: %s", request.method, request.url.path, e.status, e.code, e.message)
        return _err(e.status, e.code, e.message)

    @app.exception_handler(RequestValidationError)
    async def _val(_: Request, e: RequestValidationError):
        first = e.errors()[0] if e.errors() else {}
        loc = ".".join(str(x) for x in first.get("loc", []) if x != "body")
        return _err(422, "validation_error", f"{loc}: {first.get('msg', 'invalid')}".strip(": "))

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, e: StarletteHTTPException):
        return _err(e.status_code, "http_error", str(e.detail))

    @app.exception_handler(Exception)
    async def _any(request: Request, e: Exception):
        # the full error goes to the log (window and backend/logs/backend.log) so it can be fixed
        logging.getLogger("app").error("%s %s failed", request.method, request.url.path, exc_info=e)
        return _err(500, "internal_error", "Something went wrong on the server")
