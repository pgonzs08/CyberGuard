FROM python:3.11-slim AS builder

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt .

RUN pip install --no-cache-dir --requirement requirements.txt

# ------------------------------------------
# Stubs gRPC (generación de código a partir del .proto)
# ------------------------------------------
# Se generan con las MISMAS versiones de grpcio y protobuf que tendrá la imagen
# final: el código generado exige un protobuf en ejecución igual o más reciente
# que el del generador. grpcio-tools (que incluye protoc) solo existe en esta
# etapa; la etapa final copia el entorno virtual de la etapa builder, que no lo
# contiene. Esta etapa solo se reconstruye si cambia el .proto o el script.
FROM builder AS stubs

# Se fijan las versiones ya instaladas para que grpcio-tools no las modifique.
# pipefail: si falla cualquier comando de la tubería, falla el RUN (hadolint DL4006).
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
RUN pip freeze | grep -E '^(grpcio|protobuf)==' > /tmp/constraints.txt \
    || { echo "ERROR: añade grpcio y protobuf a requirements.txt (necesarios para generar los stubs gRPC)" >&2; exit 1; } \
    && pip install --no-cache-dir --constraint /tmp/constraints.txt grpcio-tools

COPY proto/ proto/
COPY scripts/generate_stubs.sh scripts/generate_stubs.sh

# Genera app/grpc_gen/ y comprueba que se importa: si el .proto es inválido o hay
# incompatibilidad de versiones, el build falla aquí y no en ejecución.
# El script puede llegar con saltos de línea de Windows (CRLF), que /bin/sh no admite.
RUN sed -i 's/\r$//' scripts/generate_stubs.sh \
    && sh scripts/generate_stubs.sh \
    && python -c "from app.grpc_gen import qdrant_service_pb2, qdrant_service_pb2_grpc; print('Stubs gRPC OK')"

FROM python:3.11-slim AS runner

# Directorio de trabajo
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

COPY --from=builder /opt/venv /opt/venv

ENV PATH="/opt/venv/bin:$PATH"

COPY --chown=10001:10001 . .

# Stubs gRPC generados. Se copian DESPUÉS del código para que prevalezcan sobre
# cualquier copia local obsoleta de app/grpc_gen.
COPY --from=stubs --chown=10001:10001 /app/app/grpc_gen /app/app/grpc_gen

# Usuario no root con UID/GID numéricos fijos (hadolint DL3066).
RUN groupadd -g 10001 appuser && useradd -m -u 10001 -g appuser appuser \
    && chown 10001:10001 /app
USER 10001:10001

# 8080: HTTP (healthcheck y documentación). 50051: gRPC (solo lectura).
EXPOSE 8080 50051

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]