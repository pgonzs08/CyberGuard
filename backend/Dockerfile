# ==========================================
# ETAPA 1: Builder (Instalación de dependencias)
# ==========================================
FROM python:3.11-slim AS builder

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt .

RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir --requirement requirements.txt

# ==========================================
# ETAPA 2: Stubs gRPC (Generación desde .proto)
# ==========================================
FROM builder AS stubs

# Fija las versiones exactas de grpcio y protobuf para evitar incompatibilidades
RUN pip freeze | grep -E '^(grpcio|protobuf)==' > /tmp/constraints.txt \
    || { echo "ERROR: añade grpcio y protobuf a requirements.txt (necesarios para generar los stubs gRPC)" >&2; exit 1; } \
    && pip install --no-cache-dir --constraint /tmp/constraints.txt grpcio-tools

COPY proto/ proto/
COPY scripts/generate_stubs.sh scripts/generate_stubs.sh

# Genera app/grpc_gen/ y verifica la importación en tiempo de build
RUN sh scripts/generate_stubs.sh \
    && python -c "from app.grpc_gen import qdrant_service_pb2, qdrant_service_pb2_grpc; print('Stubs gRPC OK')"

# ==========================================
# ETAPA 3: Runner (Entorno de Producción Backend)
# ==========================================
FROM python:3.11-slim AS runner

RUN groupadd -r appgroup && useradd -r -g appgroup -d /app -s /sbin/nologin appuser

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH"

COPY --from=builder /opt/venv /opt/venv
COPY --chown=appuser:appgroup . .

# Sobrescribe cualquier stub local obsoleto con los recién generados
COPY --from=stubs --chown=appuser:appgroup /app/app/grpc_gen /app/app/grpc_gen

USER appuser

# Puerto HTTP de la API FastAPI del backend
EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]