"""Read-only boundary between simulation data sources and consumers."""

from typing import Protocol

from .state import ModelIdentity, PoseSample, SimulationStatistics


class StateReader(Protocol):
    """Observe a single simulation run and world.

    Each call takes a finite, nonnegative wall-clock timeout in seconds.
    Zero permits an immediate read. Implementations raise ReadTimeoutError
    if the deadline expires, or DataUnavailableError when the requested
    data is known to be unavailable.
    """

    def list_models(self, *, timeout_s: float) -> tuple[ModelIdentity, ...]:
        """Return the model inventory. An empty world has an empty tuple."""
        ...

    def read_pose(self, model: ModelIdentity, *, timeout_s: float) -> PoseSample:
        """Return an available pose sample for the specified model."""
        ...

    def read_statistics(self, *, timeout_s: float) -> SimulationStatistics:
        """Return an available statistics snapshot for this reader's world."""
        ...
