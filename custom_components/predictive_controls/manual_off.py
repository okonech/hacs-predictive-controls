from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta

from .model import PredictiveMap

MINIMUM_OFF = timedelta(seconds=3)


def _timestamp(value: object) -> datetime:
    if not isinstance(value, str):
        raise ValueError("Manual OFF occurrence must be an encoded UTC datetime")
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() != timedelta(0):
        raise ValueError("Manual OFF occurrence must use UTC")
    return parsed.astimezone(UTC)


@dataclass(frozen=True)
class ManualOffState:
    entity_id: str
    command_at: datetime
    suppressed: bool
    recovery_after: datetime | None = None


class ManualOff:
    """Bounded lighting preference, independent of occupancy evidence."""

    def __init__(self, predictive_map: PredictiveMap) -> None:
        self._sources = {
            zone: config.manual_off_entity
            for zone, config in predictive_map.zone_configs.items()
            if config.manual_off_entity is not None
        }
        self._zones = {entity: zone for zone, entity in self._sources.items()}
        self._records: dict[str, ManualOffState] = {}

    @property
    def entity_ids(self) -> tuple[str, ...]:
        return tuple(sorted(self._zones))

    @property
    def suppressed_zones(self) -> frozenset[str]:
        return frozenset(zone for zone, state in self._records.items()
                         if state.suppressed)

    @property
    def pending_publication(self) -> bool:
        return any(state.suppressed and state.recovery_after is None
                   for state in self._records.values())

    def zone_for_entity(self, entity_id: str) -> str | None:
        return self._zones.get(entity_id)

    def configured(self, zone: str) -> bool:
        return zone in self._sources

    def state_for_zone(self, zone: str) -> ManualOffState | None:
        return self._records.get(zone)

    def accept(
        self, entity_id: str, level: str, attributes: object, received_at: datetime,
    ) -> bool:
        zone = self.zone_for_entity(entity_id)
        if zone is None or not isinstance(attributes, dict):
            return False
        if attributes.get("event_type") != "KeyPressed":
            return False
        try:
            occurred = _timestamp(level)
        except ValueError:
            return False
        previous = self._records.get(zone)
        if occurred > received_at or (
            previous is not None and occurred <= previous.command_at
        ):
            return False
        self._records[zone] = ManualOffState(entity_id, occurred, True)
        return True

    def acknowledge(
        self, zone: str, command_at: datetime, published_at: datetime,
    ) -> bool:
        state = self._records.get(zone)
        if (
            state is None or not state.suppressed or state.command_at != command_at
            or state.recovery_after is not None or published_at < command_at
        ):
            return False
        self._records[zone] = replace(
            state, recovery_after=published_at + MINIMUM_OFF,
        )
        return True

    def recover(self, zone: str, occurred: datetime, *, fresh: bool) -> bool:
        state = self._records.get(zone)
        if (
            state is None or not state.suppressed or state.recovery_after is None
            or not fresh or occurred <= state.command_at
            or occurred < state.recovery_after
        ):
            return False
        self._records[zone] = replace(state, suppressed=False)
        return True

    def store_data(self) -> dict[str, object] | None:
        if not self._records:
            return None
        return {"version": 1, "zones": {
            zone: {
                "entity_id": state.entity_id,
                "command_at": state.command_at.isoformat(),
                "suppressed": state.suppressed,
                "recovery_after": (
                    None if state.recovery_after is None
                    else state.recovery_after.isoformat()
                ),
            } for zone, state in sorted(self._records.items())
        }}

    def restore(self, raw: object, now: datetime) -> bool:
        self._records = {}
        if raw is None:
            return True
        try:
            if (
                not isinstance(raw, dict) or set(raw) != {"version", "zones"}
                or type(raw["version"]) is not int or raw["version"] != 1
                or not isinstance(raw["zones"], dict)
            ):
                raise ValueError("Invalid manual OFF state envelope")
            records: dict[str, ManualOffState] = {}
            for zone, row in raw["zones"].items():
                if not isinstance(zone, str) or not zone:
                    raise ValueError("Invalid manual OFF zone")
                if zone not in self._sources:
                    continue
                if not isinstance(row, dict) or set(row) != {
                    "entity_id", "command_at", "suppressed", "recovery_after",
                }:
                    raise ValueError("Invalid manual OFF record")
                if (
                    not isinstance(row["entity_id"], str)
                    or not row["entity_id"].startswith("event.")
                ):
                    raise ValueError("Invalid manual OFF source identity")
                if row["entity_id"] != self._sources[zone]:
                    continue
                command = _timestamp(row["command_at"])
                deadline = (
                    None if row["recovery_after"] is None
                    else _timestamp(row["recovery_after"])
                )
                if (
                    type(row["suppressed"]) is not bool or command > now
                    or (deadline is None and not row["suppressed"])
                    or (deadline is not None and (
                        deadline - command < MINIMUM_OFF
                        or deadline - now > MINIMUM_OFF
                        or (not row["suppressed"] and deadline > now)
                    ))
                ):
                    raise ValueError("Invalid manual OFF chronology")
                records[zone] = ManualOffState(
                    self._sources[zone], command, row["suppressed"], deadline,
                )
            self._records = records
            return True
        except (ValueError, TypeError, OverflowError):
            return False
