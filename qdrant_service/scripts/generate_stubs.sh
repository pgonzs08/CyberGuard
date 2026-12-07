#!/usr/bin/env sh
# Genera los stubs gRPC de Python a partir de qdrant_service.proto.
#
# Uso (desde la raíz del servicio, p. ej. backend/):
#     sh scripts/generate_stubs.sh
#
# Variables opcionales:
#     PROTO_DIR  directorio del .proto            (proto)
#     OUT_DIR    paquete Python de destino        (app/grpc_gen)
#
# IMPORTANTE: ejecútalo con las MISMAS versiones de grpcio-tools y protobuf que
# se usarán en ejecución (p. ej. en el Dockerfile, en la etapa de construcción).
# El código generado exige un `protobuf` en ejecución igual o más reciente que el
# del generador.
set -eu

PROTO_DIR="${PROTO_DIR:-proto}"
OUT_DIR="${OUT_DIR:-app/grpc_gen}"
PROTO_FILE="qdrant_service.proto"

mkdir -p "$OUT_DIR"
touch "$OUT_DIR/__init__.py"

python -m grpc_tools.protoc \
    --proto_path="$PROTO_DIR" \
    --python_out="$OUT_DIR" \
    --pyi_out="$OUT_DIR" \
    --grpc_python_out="$OUT_DIR" \
    "$PROTO_DIR/$PROTO_FILE"

# protoc genera `import qdrant_service_pb2 as ...` (importación absoluta), que
# falla dentro de un paquete. Se convierte en relativa.
GRPC_FILE="$OUT_DIR/qdrant_service_pb2_grpc.py"
sed -i.bak -E 's/^import qdrant_service_pb2 as/from . import qdrant_service_pb2 as/' "$GRPC_FILE"
rm -f "$GRPC_FILE.bak"

echo "Stubs generados en $OUT_DIR"
