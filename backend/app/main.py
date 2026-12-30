import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as NoFreeConnection

from app.account import router as account_router
from app.analyses import router as analyses_router
from app.auth import router as auth_router
from app.config import settings
from app.conversations import router as conversations_router
from app.documents import router as documents_router
from app.explanations import router as explanations_router
from app.logs import log_request
from app.papers import router as papers_router
from app.pdf import MAX_PDF_BYTES
from app.ready import router as ready_router
from app.videos import router as videos_router
from app.work import router as work_router

logger = logging.getLogger(__name__)

# A little extra room for the parts of an upload that are not the file itself.
MAX_REQUEST_BYTES = MAX_PDF_BYTES + 1024 * 1024

# Online, nobody gets a list of all addresses.
hidden = {"docs_url": None, "redoc_url": None, "openapi_url": None} if settings.online else {}
app = FastAPI(title="PaperMotion API", **hidden)
app.include_router(auth_router)
app.include_router(account_router)
app.include_router(documents_router)
app.include_router(analyses_router)
app.include_router(explanations_router)
app.include_router(videos_router)
app.include_router(papers_router)
app.include_router(conversations_router)
app.include_router(ready_router)
app.include_router(work_router)


@app.middleware("http")
async def limit_request_size(request: Request, call_next):
    # Refuse oversized requests here, before the body is read and saved to disk.
    if "transfer-encoding" in request.headers:
        return JSONResponse(status_code=411, content={"detail": "The request must state its size"})
    if int(request.headers.get("content-length", 0)) > MAX_REQUEST_BYTES:
        return JSONResponse(status_code=413, content={"detail": "The file is too large"})
    return await call_next(request)


app.middleware("http")(log_request)  # added last, so it is the outermost and also sees refused requests


@app.exception_handler(RequestValidationError)
def validation_error(request: Request, error: RequestValidationError):
    # By default FastAPI repeats the rejected input, which could be a password.
    details = [{"loc": e["loc"], "msg": e["msg"], "type": e["type"]} for e in error.errors()]
    return JSONResponse(status_code=422, content={"detail": details})


@app.exception_handler(OperationalError)
@app.exception_handler(NoFreeConnection)
def database_unavailable(request: Request, error: Exception):
    logger.error("The database is not available: %s", type(error).__name__)
    return JSONResponse(status_code=503, content={"detail": "The database is not available. Try again in a minute"})


@app.get("/health")
def health():
    return {"status": "ok"}
