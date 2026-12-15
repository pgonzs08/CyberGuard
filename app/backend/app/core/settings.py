import os

DEBUG = os.environ.get("DEBUG", "").strip().lower() in {"1", "true", "on", "yes"}
EXPIRATION_MINUTES = 3*60*24 #3 días
NVIDIA_API_KEY = os.getenv("NVIDIA_API_KEY")
MONGO_URI = os.getenv("MONGO_URI")
# Base de datos que se usa si MONGO_URI no la indica (p. ej. las URI de MongoDB Atlas).
MONGO_DB_NAME = os.getenv("MONGO_DB_NAME") or "cyberguard"