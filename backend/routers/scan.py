from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from database import get_db_session
from models import Container
from schemas import ScanContainerRead


router = APIRouter(tags=["scan"])


@router.get("/api/scan/{container_id}", response_model=ScanContainerRead)
def get_scan_container(container_id: uuid.UUID, session: Session = Depends(get_db_session)) -> Container:
    """Return the read-only container data used by public scan views."""
    return _get_scan_container_or_404(session, container_id)


def _get_scan_container_or_404(session: Session, container_id: uuid.UUID) -> Container:
    """Load one container with related data for public scan views."""
    statement = (
        select(Container)
        .options(
            selectinload(Container.images),
            selectinload(Container.room),
            selectinload(Container.tags),
        )
        .where(Container.id == container_id)
    )
    container = session.execute(statement).scalar_one_or_none()
    if container is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Container not found.")
    return container
