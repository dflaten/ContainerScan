from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
import sys
import uuid

from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from models import Container, Image, Room
from routers.scan import get_scan_container


@dataclass
class FakeResult:
    """Simple query-result wrapper used by scan router unit tests."""

    items: list[object]

    def scalar_one_or_none(self) -> object | None:
        """Return exactly one item or `None`."""
        if not self.items:
            return None
        if len(self.items) > 1:
            raise AssertionError("Expected at most one item.")
        return self.items[0]


@dataclass
class FakeSession:
    """In-memory session stub for scan router tests."""

    containers: dict[uuid.UUID, Container] = field(default_factory=dict)

    def execute(self, statement: object) -> FakeResult:
        """Simulate single-container `SELECT` queries."""
        entity = statement.column_descriptions[0]["entity"]
        if entity is not Container:
            raise AssertionError(f"Unexpected entity: {entity!r}")

        items = list(self.containers.values())
        for criterion in statement._where_criteria:
            if not hasattr(criterion, "left") or not hasattr(criterion, "right"):
                continue
            column_name = criterion.left.name
            value = criterion.right.value
            items = [item for item in items if getattr(item, column_name) == value]
        return FakeResult(items)


def _build_room(*, name: str) -> Room:
    return Room(id=uuid.uuid4(), name=name, created_at=datetime.now(timezone.utc))


def _build_image(*, container_id: uuid.UUID, sort_order: int, caption: str | None = None) -> Image:
    return Image(
        id=uuid.uuid4(),
        container_id=container_id,
        filename=f"{container_id}-{sort_order}.jpg",
        uploaded_at=datetime.now(timezone.utc),
        is_primary=sort_order == 0,
        caption=caption,
        sort_order=sort_order,
    )


def _build_container(
    *,
    code: str,
    name: str,
    description: str,
    room: Room,
    color: str = "#3B82F6",
) -> Container:
    now = datetime.now(timezone.utc)
    return Container(
        id=uuid.uuid4(),
        code=code,
        name=name,
        description=description,
        color=color,
        room_id=room.id,
        created_at=now,
        updated_at=now,
        room=room,
        images=[],
    )


def test_get_scan_container_returns_read_only_container_data() -> None:
    """Verify public scan data includes room and image metadata."""
    room = _build_room(name="Garage")
    container = _build_container(
        code="AA-11",
        name="Hardware Bin",
        description="screws bolts nails",
        room=room,
    )
    image = _build_image(container_id=container.id, sort_order=0, caption="Front view")
    container.images = [image]
    session = FakeSession(containers={container.id: container})

    result = get_scan_container(container.id, session)

    assert result.id == container.id
    assert result.room.name == "Garage"
    assert result.color == "#3B82F6"
    assert result.images[0].url == f"/images/{image.filename}"


def test_get_scan_container_raises_not_found_for_missing_container() -> None:
    """Verify a missing scan container returns a 404-style error."""
    session = FakeSession()

    try:
        get_scan_container(uuid.uuid4(), session)
    except HTTPException as exc:
        assert exc.status_code == 404
        assert exc.detail == "Container not found."
    else:
        raise AssertionError("Expected missing scan lookup to raise HTTPException")
