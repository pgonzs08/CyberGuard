"""
FastAPI Server
"""

import asyncio
import logging
import sys
from contextlib import asynccontextmanager, suppress

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.api_router import router as api_router
from app.core import settings
from app.services.chat import get_chat
from app.services.mongo_service import get_mongo_service
from app.services.qdrant_service import close_qdrant_service, get_qdrant_service

MONGO_URI = settings.MONGO_URI
DEBUG = settings.DEBUG
EXPIRATION_MINUTES = settings.EXPIRATION_MINUTES

logger = logging.getLogger("uvicorn")


async def _log_knowledge_base_status(qdrant_service) -> None:
    """Registra el estado de qdrant_service al arrancar, sin bloquear el arranque.

    Es una fotografía puntual: mientras el microservicio se inicializa (primera
    carga de datos) puede aparecer DEGRADED y pasar a SERVING poco después.
    """
    try:
        health = await qdrant_service.aget_health()
    except Exception as exc:  # noqa: BLE001
        logger.warning("qdrant_service no está disponible todavía: %s", exc)
        return
    detail = ", ".join(f"{c['name']}: {c['documents_count']} documentos" for c in health["collections"])
    logger.info("qdrant_service: %s (%s)", health["status"], detail or "sin colecciones")

@asynccontextmanager
async def lifespan(app: FastAPI):

    app.state.qdrant_service = get_qdrant_service()
    app.state.mongo_service = get_mongo_service()
    app.state.chat = get_chat(app.state.qdrant_service, app.state.mongo_service)
    status_task = asyncio.create_task(_log_knowledge_base_status(app.state.qdrant_service))

    #Yield back the application
    yield

    status_task.cancel()
    with suppress(asyncio.CancelledError):
        await status_task
    close_qdrant_service()


#Crear la app
app = FastAPI(title="CiberGuard API", lifespan=lifespan, debug=DEBUG)

@app.get("/")
async def root():
    return {"message": "CyberGuard Backend Server is Running"}

#Incluir los routers a servicios
app.include_router(api_router, prefix="/api")

origins = [
    "http://localhost:5173", 
    "http://localhost:80",    
    "http://localhost",
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

def main(argv=sys.argv[1:]):
    try:
        uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=DEBUG)
    except KeyboardInterrupt:
        pass

if __name__ == "__main__":
    main()