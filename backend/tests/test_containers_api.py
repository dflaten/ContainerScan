from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
import sys
from unittest.mock import patch
import uuid

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.sql import operators, visitors
from sqlalchemy.sql.elements import BindParameter, BooleanClauseList
from sqlalchemy.sql.selectable import Exists

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from models import Container, Image, Label, Room
from routers.containers import (
    delete_container,
    get_container,
    list_containers,
    update_container,
)
from schemas import ContainerUpdate
from utils.qr_labels import build_scan_url


@dataclass
class FakeResult:
    """Simple query-result wrapper used by container router unit tests."""

    items: list[object]

    def scalars(self) -> FakeResult:
        """Return self to mimic SQLAlchemy's scalar result API.

        Returns:
            FakeResult: The current fake result object.
        """
        return self

    def all(self) -> list[object]:
        """Return all stored result items.

        Returns:
            list[object]: The items captured for this fake query result.
        """
        return self.items

    def scalar_one_or_none(self) -> object | None:
        """Return exactly one item or `None`.

        Returns:
            object | None: The single matching item, if present.
        """
        if not self.items:
            return None
        if len(self.items) > 1:
            raise AssertionError("Expected at most one item.")
        return self.items[0]


@dataclass
class FakeSession:
    """In-memory session stub for container router tests."""

    rooms: dict[uuid.UUID, Room] = field(default_factory=dict)
    labels: dict[uuid.UUID, Label] = field(default_factory=dict)
    containers: dict[uuid.UUID, Container] = field(default_factory=dict)
    images: dict[uuid.UUID, Image] = field(default_factory=dict)
    pending_add: object | None = None
    pending_delete: object | None = None
    rollbacks: int = 0

    def execute(self, statement: object) -> FakeResult:
        """Simulate simple `SELECT` queries for containers.

        Args:
            statement: SQLAlchemy statement to evaluate.

        Returns:
            FakeResult: Fake scalar result rows matching the statement.
        """
        entity = statement.column_descriptions[0]["entity"]

        if entity is Container:
            items = list(self.containers.values())
            for criterion in statement._where_criteria:
                items = [item for item in items if _matches_criterion(item, criterion)]
            items.sort(key=lambda item: (item.created_at, item.code), reverse=True)
            return FakeResult(items)

        raise AssertionError(f"Unexpected entity: {entity!r}")

    def add(self, instance: object) -> None:
        """Stage one object for insertion on the next commit.

        Args:
            instance: ORM instance to store when committed.
        """
        self.pending_add = instance

    def get(self, model: type[object], identifier: uuid.UUID) -> object | None:
        """Look up a room, label, or container by identifier.

        Args:
            model: ORM type being requested.
            identifier: Resource identifier to resolve.

        Returns:
            object | None: The matching resource, if present.
        """
        if model is Room:
            return self.rooms.get(identifier)
        if model is Label:
            return self.labels.get(identifier)
        if model is Container:
            return self.containers.get(identifier)
        raise AssertionError(f"Unexpected model: {model!r}")

    def commit(self) -> None:
        """Apply staged changes and enforce fake integrity constraints."""
        if isinstance(self.pending_add, Container):
            self._store_container(self.pending_add)
        elif isinstance(self.pending_delete, Container):
            self._delete_container(self.pending_delete)
        else:
            self._validate_current_state()

        self.pending_add = None
        self.pending_delete = None

    def refresh(self, _: object) -> None:
        """Mirror SQLAlchemy's refresh API as a no-op for tests.

        Returns:
            None: Always returns `None`.
        """
        return None

    def delete(self, instance: object) -> None:
        """Stage one object for deletion on the next commit.

        Args:
            instance: ORM instance to remove when committed.
        """
        self.pending_delete = instance

    def rollback(self) -> None:
        """Clear staged changes and increment the rollback counter."""
        self.pending_add = None
        self.pending_delete = None
        self.rollbacks += 1

    def _store_container(self, container: Container) -> None:
        """Persist a container in the in-memory store.

        Args:
            container: Container instance to store.
        """
        if any(existing.code == container.code and existing.id != container.id for existing in self.containers.values()):
            raise _integrity_error()
        self.containers[container.id] = container

    def _delete_container(self, container: Container) -> None:
        """Delete a container and any related image records.

        Args:
            container: Container instance to delete.
        """
        self.containers.pop(container.id, None)
        image_ids = [
            image_id for image_id, image in self.images.items() if image.container_id == container.id
        ]
        for image_id in image_ids:
            self.images.pop(image_id, None)

    def _validate_current_state(self) -> None:
        """Ensure fake uniqueness constraints still hold after updates."""
        codes = [container.code for container in self.containers.values()]
        if len(codes) != len(set(codes)):
            raise _integrity_error()


def _integrity_error() -> IntegrityError:
    """Construct a generic integrity error for fake-session tests.

    Returns:
        IntegrityError: Constraint-style error used by router tests.
    """
    return IntegrityError("statement", {}, Exception("constraint violation"))


def _matches_criterion(container: Container, criterion: object) -> bool:
    """Evaluate the small subset of SQLAlchemy criteria used by container queries."""
    if isinstance(criterion, BooleanClauseList):
        return any(_matches_criterion(container, clause) for clause in criterion.clauses)

    if isinstance(criterion, Exists):
        bind_values = [
            node.value
            for node in visitors.iterate(criterion)
            if isinstance(node, BindParameter)
        ]
        return any(tag.id in bind_values for tag in container.tags)

    operator = criterion.operator
    if operator is operators.eq:
        return getattr(container, criterion.left.name) == criterion.right.value
    if operator is operators.ilike_op:
        value = getattr(container, criterion.left.name) or ""
        return re.fullmatch(
            _like_pattern_to_regex(criterion.right.value),
            value,
            flags=re.IGNORECASE | re.DOTALL,
        ) is not None

    raise AssertionError(f"Unsupported criterion: {criterion!r}")


def _like_pattern_to_regex(pattern: str) -> str:
    """Translate the escaped SQL LIKE patterns produced by the container search query."""
    regex: list[str] = []
    index = 0
    while index < len(pattern):
        char = pattern[index]
        if char == "\\" and index + 1 < len(pattern):
            regex.append(re.escape(pattern[index + 1]))
            index += 2
            continue
        if char == "%":
            regex.append(".*")
        elif char == "_":
            regex.append(".")
        else:
            regex.append(re.escape(char))
        index += 1
    return "".join(regex)


def _build_room(*, name: str) -> Room:
    """Build a room fixture object for unit tests.

    Args:
        name: Room name to assign.

    Returns:
        Room: Unsaved room instance.
    """
    return Room(id=uuid.uuid4(), name=name, created_at=datetime.now(timezone.utc))


def _build_label(*, name: str, color: str | None = None) -> Label:
    """Build a label fixture object for unit tests.

    Args:
        name: Label name to assign.
    Returns:
        Label: Unsaved label instance.
    """
    return Label(
        id=uuid.uuid4(),
        name=name,
        created_at=datetime.now(timezone.utc),
    )


def _build_container(
    *,
    code: str,
    name: str,
    room_id: uuid.UUID | None,
    label_id: uuid.UUID | None,
    color: str = "#3B82F6",
    created_at: datetime | None = None,
    description: str = "",
    tags: list[Label] | None = None,
) -> Container:
    """Build a container fixture object for unit tests.

    Args:
        code: Container code to assign.
        name: Container name to assign.
        room_id: Related room identifier.
        label_id: Related label identifier.
        created_at: Optional creation timestamp override.
        description: Description text to assign.

    Returns:
        Container: Unsaved container instance.
    """
    timestamp = created_at or datetime.now(timezone.utc)
    return Container(
        id=uuid.uuid4(),
        code=code,
        name=name,
        description=description,
        color=color,
        room_id=room_id,
        label_id=label_id,
        created_at=timestamp,
        updated_at=timestamp,
        room=None,
        label=None,
        tags=[] if tags is None else tags,
        images=[],
    )


def _build_image(*, container_id: uuid.UUID, sort_order: int, caption: str | None = None) -> Image:
    """Build an image fixture object for unit tests.

    Args:
        container_id: Parent container identifier.
        sort_order: Ordering value for the image.
        caption: Optional caption text.

    Returns:
        Image: Unsaved image instance.
    """
    return Image(
        id=uuid.uuid4(),
        container_id=container_id,
        filename=f"{container_id}-{sort_order}.jpg",
        uploaded_at=datetime.now(timezone.utc),
        is_primary=sort_order == 0,
        caption=caption,
        sort_order=sort_order,
    )


def test_container_update_and_delete_cover_happy_path_and_fk_validation() -> None:
    """Verify container listing, detail, update, delete, and FK validation behavior."""
    room = _build_room(name="Garage")
    next_room = _build_room(name="Attic")
    label = _build_label(name="Tools", color="#AABBCC")
    next_label = _build_label(name="Seasonal", color="#112233")
    older = datetime.now(timezone.utc) - timedelta(days=1)
    newer = datetime.now(timezone.utc)

    existing_container = _build_container(
        code="AA-11",
        name="Existing Box",
        room_id=room.id,
        label_id=label.id,
        created_at=older,
        description="wrenches and sockets",
        tags=[label],
    )
    image = _build_image(container_id=existing_container.id, sort_order=0, caption="front")
    existing_container.images = [image]

    newer_container = _build_container(
        code="ZZ-99",
        name="Newer Box",
        room_id=room.id,
        label_id=label.id,
        created_at=newer,
        description="holiday lights",
        tags=[label],
    )

    session = FakeSession(
        rooms={room.id: room, next_room.id: next_room},
        labels={label.id: label, next_label.id: next_label},
        containers={
            existing_container.id: existing_container,
            newer_container.id: newer_container,
        },
        images={image.id: image},
    )

    containers = list_containers(session)
    assert [item.code for item in containers] == ["ZZ-99", "AA-11"]

    fetched = get_container(existing_container.id, session)
    assert fetched.images[0].caption == "front"

    updated = update_container(
        existing_container.id,
        ContainerUpdate(
            name=" Garage Tools ",
            description=" drills and screws ",
            color="#EF4444",
            room_id=next_room.id,
            tag_ids=[next_label.id],
        ),
        session,
    )
    assert updated.name == "Garage Tools"
    assert updated.description == "drills and screws"
    assert updated.color == "#EF4444"
    assert updated.room_id == next_room.id
    assert updated.code == "AA-11"
    assert updated.label_id == next_label.id
    assert updated.tags == [next_label]

    delete_response = delete_container(existing_container.id, session)
    assert delete_response.status_code == 204
    assert existing_container.id not in session.containers
    assert image.id not in session.images

    try:
        update_container(
            newer_container.id,
            ContainerUpdate(
                name="Missing Room",
                description="",
                color="#3B82F6",
                room_id=uuid.uuid4(),
                tag_ids=[label.id],
            ),
            session,
        )
    except HTTPException as exc:
        assert exc.status_code == 404
        assert exc.detail == "Room not found."
    else:
        raise AssertionError("Expected missing room validation to raise HTTPException")

    try:
        update_container(
            newer_container.id,
            ContainerUpdate(
                name="Missing Label",
                description="",
                color="#3B82F6",
                room_id=room.id,
                tag_ids=[uuid.uuid4()],
            ),
            session,
        )
    except HTTPException as exc:
        assert exc.status_code == 404
        assert exc.detail == "Tag not found."
    else:
        raise AssertionError("Expected missing label validation to raise HTTPException")


def test_container_endpoints_raise_not_found_for_missing_records() -> None:
    """Verify missing container lookups return 404-style errors."""
    session = FakeSession()

    try:
        get_container(uuid.uuid4(), session)
    except HTTPException as exc:
        assert exc.status_code == 404
        assert exc.detail == "Container not found."
    else:
        raise AssertionError("Expected missing container detail to raise HTTPException")

    try:
        delete_container(uuid.uuid4(), session)
    except HTTPException as exc:
        assert exc.status_code == 404
        assert exc.detail == "Container not found."
    else:
        raise AssertionError("Expected missing container delete to raise HTTPException")


def test_list_containers_supports_search_and_combined_filters() -> None:
    """Verify container listing supports search, room, and tag filters together."""
    garage = _build_room(name="Garage")
    attic = _build_room(name="Attic")
    tools = _build_label(name="Tools", color="#AABBCC")
    seasonal = _build_label(name="Seasonal", color="#112233")
    base_time = datetime.now(timezone.utc)

    hardware = _build_container(
        code="AA-11",
        name="Hardware Bin",
        room_id=garage.id,
        label_id=tools.id,
        created_at=base_time - timedelta(days=2),
        description="screws bolts nails",
        tags=[tools],
    )
    camping = _build_container(
        code="BC-23",
        name="Camping Gear",
        room_id=attic.id,
        label_id=seasonal.id,
        created_at=base_time - timedelta(days=1),
        description="tent stakes lantern",
        tags=[seasonal],
    )
    holiday = _build_container(
        code="ZX-90",
        name="Holiday Lights",
        room_id=garage.id,
        label_id=seasonal.id,
        created_at=base_time,
        description="christmas lights extension cords",
        tags=[seasonal],
    )

    session = FakeSession(
        rooms={garage.id: garage, attic.id: attic},
        labels={tools.id: tools, seasonal.id: seasonal},
        containers={
            hardware.id: hardware,
            camping.id: camping,
            holiday.id: holiday,
        },
    )

    assert [item.code for item in list_containers(search="tent", session=session)] == ["BC-23"]
    assert [item.code for item in list_containers(search="stak", session=session)] == ["BC-23"]
    assert [item.code for item in list_containers(search="ligh", session=session)] == ["ZX-90"]
    assert [item.code for item in list_containers(search="ard", session=session)] == ["AA-11"]
    assert [item.code for item in list_containers(search="camp ge", session=session)] == ["BC-23"]
    assert [item.code for item in list_containers(search="zx-90", session=session)] == ["ZX-90"]
    assert [item.code for item in list_containers(room_id=garage.id, session=session)] == ["ZX-90", "AA-11"]
    assert [item.code for item in list_containers(tag_id=seasonal.id, session=session)] == ["ZX-90", "BC-23"]
    assert [
        item.code
        for item in list_containers(
            search="lights",
            room_id=garage.id,
            tag_id=seasonal.id,
            session=session,
        )
    ] == ["ZX-90"]
    assert [item.code for item in list_containers(search="   ", session=session)] == [
        "ZX-90",
        "BC-23",
        "AA-11",
    ]


def test_build_scan_url_uses_public_base_url_without_double_slashes() -> None:
    """Verify scan URLs are built from the configured LAN origin."""
    with patch(
        "utils.qr_labels.get_settings",
        return_value=type("Settings", (), {"public_base_url": "http://homeindex.local/"})(),
    ):
        scan_url = build_scan_url(uuid.UUID("12345678-1234-5678-1234-567812345678"))

    assert scan_url == "http://homeindex.local/scan/12345678-1234-5678-1234-567812345678"
