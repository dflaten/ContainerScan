from __future__ import annotations

from io import BytesIO
import uuid

from config import get_settings


def build_scan_url(container_id: uuid.UUID) -> str:
    """Build the stable LAN URL encoded into a container QR code."""
    base_url = get_settings().public_base_url.rstrip("/")
    return f"{base_url}/scan/{container_id}"


def render_qr_code_png(*, container_id: uuid.UUID, size: int = 420) -> bytes:
    """Render only the QR code itself as PNG bytes for sheet previews."""
    import qrcode
    from PIL import Image

    scan_url = build_scan_url(container_id)
    qr_image = qrcode.make(scan_url).convert("RGB")
    qr_image = qr_image.resize((size, size), Image.Resampling.NEAREST)

    buffer = BytesIO()
    qr_image.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()
