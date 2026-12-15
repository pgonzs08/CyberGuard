import asyncio
import time
from enum import Enum

from langchain_core.messages import AIMessage, BaseMessage, SystemMessage
from langchain_nvidia_ai_endpoints import ChatNVIDIA


class NodeStatus(str, Enum):
    WAITING = "WAITING"
    CONNECTED = "CONNECTED"
    FAILED = "FAILED"


class CircuitBreakerOpenError(RuntimeError):
    """Se lanza cuando el circuit breaker está abierto y bloquea nuevas llamadas."""


class AgentNode:
    def __init__(
        self,
        system_prompt: str = "",
        failure_threshold: int = 3,
        recovery_timeout: float = 30.0,
        **model_kwargs,
    ):
        if failure_threshold < 1:
            raise ValueError("failure_threshold debe ser al menos 1.")
        if recovery_timeout < 0:
            raise ValueError("recovery_timeout no puede ser negativo.")

        # No conectamos en __init__: solo guardamos la configuración
        self._model_kwargs = model_kwargs
        self.llm: ChatNVIDIA | None = None
        self.system_prompt = system_prompt

        # Configuración del circuit breaker
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout

        # Estado interno
        self._status: NodeStatus = NodeStatus.WAITING
        self._failure_count: int = 0
        self._opened_at: float | None = None
        self._half_open_probe: bool = False
        self._lock = asyncio.Lock()
        self._init_lock = asyncio.Lock()

    @property
    def status(self) -> NodeStatus:
        """Estado actual visible desde fuera de la clase."""
        if self._opened_at is not None:
            elapsed = time.monotonic() - self._opened_at
            if elapsed >= self.recovery_timeout:
                return NodeStatus.WAITING
            return NodeStatus.FAILED
        return self._status

    async def reset(self) -> None:
        """Reinicia manualmente el circuit breaker al estado inicial."""
        async with self._lock:
            self._failure_count = 0
            self._opened_at = None
            self._half_open_probe = False
            self._status = NodeStatus.WAITING

    def _raise_if_open(self) -> None:
        """Lanza CircuitBreakerOpenError si el circuito sigue en periodo de enfriamiento."""
        if self._opened_at is not None:
            elapsed = time.monotonic() - self._opened_at
            if elapsed < self.recovery_timeout:
                remaining = self.recovery_timeout - elapsed
                raise CircuitBreakerOpenError(
                    f"Circuit breaker abierto (NIM no disponible). "
                    f"Reintento en {remaining:.1f}s."
                )

    async def _record_failure(self, is_probe: bool) -> None:
        async with self._lock:
            self._failure_count += 1
            self._half_open_probe = False

            if is_probe or self._failure_count >= self.failure_threshold:
                self._opened_at = time.monotonic()
                self._status = NodeStatus.FAILED
            else:
                self._status = NodeStatus.WAITING

    async def _get_or_create_llm(self, is_probe: bool) -> ChatNVIDIA:
        """Instancia ChatNVIDIA bajo demanda sin bloquear el event loop."""
        if self.llm is not None:
            return self.llm

        async with self._init_lock:
            if self.llm is not None:
                return self.llm

            # Revalida por si una llamada concurrente acaba de abrir el circuito
            if not is_probe:
                async with self._lock:
                    self._raise_if_open()

            try:
                self.llm = await asyncio.to_thread(ChatNVIDIA, **self._model_kwargs)
            except Exception:
                await self._record_failure(is_probe)
                raise

            return self.llm

    async def __call__(self, messages: list[BaseMessage]) -> AIMessage:
        """Invocación asíncrona al LLM protegida por el circuit breaker."""
        is_probe = False

        async with self._lock:
            self._raise_if_open()
            if self._opened_at is not None:
                # Tiempo cumplido (half-open): solo pasa una petición de prueba
                if self._half_open_probe:
                    raise CircuitBreakerOpenError(
                        "Circuit breaker en prueba de reconexión; espera el resultado."
                    )
                self._half_open_probe = True
                self._status = NodeStatus.WAITING
                is_probe = True

        payload = (
            [SystemMessage(content=self.system_prompt), *messages]
            if self.system_prompt
            else messages
        )

        try:
            llm = await self._get_or_create_llm(is_probe=is_probe)
            try:
                response = await llm.ainvoke(payload)
            except Exception:
                await self._record_failure(is_probe)
                raise
        except asyncio.CancelledError:
            if is_probe:
                async with self._lock:
                    self._half_open_probe = False
            raise

        async with self._lock:
            self._failure_count = 0
            self._opened_at = None
            self._half_open_probe = False
            self._status = NodeStatus.CONNECTED

        return response