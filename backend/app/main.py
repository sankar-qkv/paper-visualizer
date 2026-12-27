from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.auth import router as auth_router
from app.documents import router as documents_router

app = FastAPI(title="PaperMotion API")
app.include_router(auth_router)
app.include_router(documents_router)


@app.exception_handler(RequestValidationError)
def validation_error(request: Request, error: RequestValidationError):
    # By default FastAPI repeats the rejected input, which could be a password.
    details = [{"loc": e["loc"], "msg": e["msg"], "type": e["type"]} for e in error.errors()]
    return JSONResponse(status_code=422, content={"detail": details})


@app.get("/health")
def health():
    return {"status": "ok"}
