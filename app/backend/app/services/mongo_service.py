from datetime import UTC, datetime

from motor.motor_asyncio import AsyncIOMotorClient

from app.core.settings import MONGO_DB_NAME, MONGO_URI
from app.model.conversation import Conversation, ConversationDAL, MessageEntry


class MongoService:
    def __init__(self):

        # Instancia el cliente asíncrono requerido por el DAL
        self._client = AsyncIOMotorClient(MONGO_URI)
        # La base de datos de la URI si la indica; si no, MONGO_DB_NAME.
        self._db = self._client.get_default_database(default=MONGO_DB_NAME)
        
        # Inicializa la capa de acceso a datos de conversaciones
        self._conversation_dal = ConversationDAL(self._db.get_collection("conversations"))

    async def get_conversations(self):
        return await self._conversation_dal.list_conversations()


    async def get_conversation_history(self, conversation_id: str, limit: int) -> Conversation | None:

        conversation = await self._conversation_dal.get_conversation(conversation_id)

        conversation.content = conversation.content[-limit:]

        return conversation

    async def create_conversation(self, owner:str, conversation_name:str)-> str:

        id = await self._conversation_dal.create_conversation(owner=owner, name=conversation_name)

        return id

    async def add_message(self, conversation_id, message, role) -> Conversation:
        msg = MessageEntry(content=message, role=role, timetag=datetime.now(tz=UTC).isoformat())
        conversation = await self._conversation_dal.add_message(id=conversation_id, message=msg)

        return conversation

# Función de dependencia (Dependency Injection) para FastAPI
def get_mongo_service() -> MongoService:
    """
    Fábrica que instancia el servicio de MongoDB y su DAL asociado.
    """
    return MongoService()