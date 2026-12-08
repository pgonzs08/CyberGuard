"""UpdateWorker: ejecuta de forma autónoma las sincronizaciones (README 7.5).

Cada fuente (CVEs ahora, MITRE ATT&CK cuando exista) corre en su PROPIA tarea,
de modo que el fallo de una no afecta a la otra. Es el único disparador de la
ingestión: nada de lo que recibe el backend puede iniciarla.

PLANIFICACIÓN
-------------
  * Nunca sincronizada (o pendiente de reconstrucción): empieza enseguida.
  * Con una sincronización reciente: espera lo que falte hasta cumplir
    `SYNC_INTERVAL_HOURS` desde la última satisfactoria. Así, reiniciar el
    contenedor no provoca sincronizaciones de más.
  * Tras un fallo: reintenta pasados `SYNC_RETRY_MINUTES`, el doble en cada
    fallo consecutivo, sin superar el intervalo normal.

El arranque no se bloquea: `start()` solo crea las tareas.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from app.config import Settings

logger = logging.getLogger("qdrant_service.worker")

# Pausa antes de la primera sincronización, para no competir con el arranque.
_STARTUP_DELAY_SECONDS = 5.0


class SyncTask(Protocol):
    """Lo que UpdateWorker necesita de cada fuente."""

    name: str

    async def run(self) -> Any: ...

    async def last_success_at(self) -> datetime | None: ...


class UpdateWorker:
    def __init__(self, settings: Settings, tasks: Sequence[SyncTask]) -> None:
        self._enabled = settings.sync_enabled
        self._interval = settings.sync_interval_seconds
        self._retry_base = settings.sync_retry_minutes * 60
        self._tasks = list(tasks)
        self._stop = asyncio.Event()
        self._running: list[asyncio.Task[None]] = []

    def start(self) -> None:
        """Lanza una tarea por fuente. No bloquea."""
        if not self._enabled:
            logger.info("Sincronización automática desactivada (SYNC_ENABLED=false)")
            return
        if self._running:
            return
        self._stop.clear()
        self._running = [
            asyncio.create_task(self._loop(t), name=f"sync-{t.name}") for t in self._tasks
        ]
        logger.info(
            "UpdateWorker iniciado: %s, cada %.1f h",
            [t.name for t in self._tasks], self._interval / 3600,
        )

    async def stop(self) -> None:
        """Detiene las tareas. Una sincronización en curso se cancela: es segura de
        repetir, porque cada página escrita ya es definitiva."""
        self._stop.set()
        for task in self._running:
            task.cancel()
        for task in self._running:
            with contextlib.suppress(asyncio.CancelledError):
                await task
        self._running = []

    # ------------------------------------------------------------------
    async def _loop(self, task: SyncTask) -> None:
        failures = 0
        delay = await self._initial_delay(task)
        while True:
            if await self._wait(delay):
                return
            try:
                await task.run()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - la tarea debe sobrevivir a cualquier fallo
                failures += 1
                delay = min(self._retry_base * 2 ** (failures - 1), self._interval)
                logger.error(
                    "Sincronización '%s' fallida (%s: %s). Reintento en %.0f s",
                    task.name, type(exc).__name__, exc, delay,
                )
            else:
                failures = 0
                delay = self._interval

    async def _initial_delay(self, task: SyncTask) -> float:
        try:
            last = await task.last_success_at()
        except Exception as exc:  # noqa: BLE001
            logger.warning("No se pudo leer la última sincronización de '%s': %s", task.name, exc)
            last = None
        if last is None:
            return _STARTUP_DELAY_SECONDS
        elapsed = (datetime.now(UTC) - last).total_seconds()
        return max(_STARTUP_DELAY_SECONDS, self._interval - elapsed)

    async def _wait(self, seconds: float) -> bool:
        """Espera; devuelve True si se pidió detener el worker."""
        try:
            await asyncio.wait_for(self._stop.wait(), timeout=seconds)
        except TimeoutError:
            return False
        return True