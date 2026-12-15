# ==========================================
# ETAPA 1: Builder (Instalación de dependencias)
# ==========================================
# Se elige python:3.11-slim (Debian minimalista con glibc) frente a python:3.11-alpine
# (musl) para garantizar compatibilidad directa con ruedas binarias precompiladas
# (FastAPI, Pydantic, drivers de MongoDB/gRPC) sin compilar desde fuente,
# manteniendo al mismo tiempo una imagen ligera sin paquetes de desarrollo innecesarios.
FROM python:3.11-slim AS builder

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Crear entorno virtual aislado para transferir solo las dependencias instaladas
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Copiar únicamente requirements.txt primero para optimizar la caché de capas de Docker
COPY requirements.txt .
RUN pip install --no-cache-dir --requirement requirements.txt

# ==========================================
# ETAPA 2: Stubs gRPC (Generación de código a partir del .proto)
# ==========================================
# Los stubs de qdrant_service se generan aquí, con las MISMAS versiones de grpcio y
# protobuf que tendrá la imagen final: el código generado exige un protobuf en
# ejecución igual o más reciente que el del generador, y generarlo en el propio
# build evita desajustes. Esta etapa solo se reconstruye si cambia el .proto o el
# script, no cuando cambia el código de la aplicación.
#
# grpcio-tools (que incluye el compilador protoc) vive únicamente en esta etapa:
# la etapa final copia el entorno virtual de la etapa 1, que no lo contiene.
FROM builder AS stubs

# Se fijan las versiones de grpcio y protobuf ya instaladas para que grpcio-tools
# no las modifique. Ambos paquetes deben estar en requirements.txt.
# pipefail: si falla cualquier comando de la tubería, falla el RUN (hadolint DL4006).
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
RUN pip freeze | grep -E '^(grpcio|protobuf)==' > /tmp/constraints.txt \
    || { echo "ERROR: añade grpcio y protobuf a requirements.txt (necesarios para generar los stubs gRPC)" >&2; exit 1; } \
    && pip install --no-cache-dir --constraint /tmp/constraints.txt grpcio-tools

COPY proto/ proto/
COPY scripts/generate_stubs.sh scripts/generate_stubs.sh

# Genera app/grpc_gen/ y comprueba que se importa correctamente: si el .proto es
# inválido o hay incompatibilidad de versiones, el build falla aquí y no en producción.
# El script puede llegar con saltos de línea de Windows (CRLF), que /bin/sh no admite.
RUN sed -i 's/\r$//' scripts/generate_stubs.sh \
    && sh scripts/generate_stubs.sh \
    && python -c "from app.grpc_gen import qdrant_service_pb2, qdrant_service_pb2_grpc; print('Stubs gRPC OK')"

# ==========================================
# ETAPA 3: Runner (Entorno de Producción)
# ==========================================
# Imagen base minimalista sin herramientas de compilación ni caché de pip.
FROM python:3.11-slim AS runner

# Principio de mínimo privilegio: creación de grupo y usuario no root del sistema.
# UID/GID numéricos fijos para que se resuelvan igual en el host (hadolint DL3066).
RUN groupadd -r -g 10001 appgroup && useradd -r -u 10001 -g appgroup -d /app -s /sbin/nologin appuser

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH"

# Copiar únicamente el entorno virtual desde la etapa builder
COPY --from=builder /opt/venv /opt/venv

# Copiar el código de la aplicación asignando propiedad al usuario no root
COPY --chown=10001:10001 . .

# Copiar los stubs gRPC generados. Se hace DESPUÉS del código de la aplicación para
# que prevalezcan sobre cualquier copia local obsoleta de app/grpc_gen.
COPY --from=stubs --chown=10001:10001 /app/app/grpc_gen /app/app/grpc_gen

USER 10001:10001

# Puerto HTTP de la API FastAPI
EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
