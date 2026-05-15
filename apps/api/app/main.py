from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.routes.batches import router as batches_router
from app.api.v1.routes.documents import router as documents_router
from app.api.v1.routes.extractions import router as extractions_router
from app.api.v1.routes.health import router as health_router
from app.api.v1.routes.suppliers import router as suppliers_router

app = FastAPI(title="Spear Docs API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router, prefix="/api/v1")
app.include_router(documents_router, prefix="/api/v1")
app.include_router(extractions_router, prefix="/api/v1")
app.include_router(suppliers_router, prefix="/api/v1")
app.include_router(batches_router, prefix="/api/v1")


@app.get("/")
def root():
    return {"message": "Spear Docs API is running"}