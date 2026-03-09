"""
Camera auto-discovery API router.

Endpoint: GET /api/discover
Scans the local network via ONVIF WS-Discovery and returns a list of
discovered cameras with suggested Frigate config YAML snippets.
"""

import logging
from typing import Optional

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse

from frigate.util.camera_discovery import discover_onvif_cameras

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["discovery"])


@router.get("/discover")
def scan_for_cameras(
    timeout: int = Query(
        default=5,
        ge=1,
        le=30,
        description="Seconds to wait for WS-Discovery responses",
    ),
    interface_ip: Optional[str] = Query(
        default=None,
        description="Bind discovery to a specific network interface IP (optional)",
    ),
) -> JSONResponse:
    """
    Scan the local network for ONVIF-compatible IP cameras.

    Uses UDP WS-Discovery (multicast 239.255.255.250:3702) which is the ONVIF
    standard for camera advertisement. Returns a list of discovered cameras
    alongside ready-to-paste Frigate camera config YAML snippets.

    Example response:
    ```json
    {
      "count": 2,
      "cameras": [
        {
          "ip": "192.168.1.50",
          "name": "front_door",
          "onvif_url": "http://192.168.1.50/onvif/device_service",
          "rtsp_url": "rtsp://USER:PASSWORD@192.168.1.50:554/stream1",
          "config_yaml": "# Paste under cameras: in config.yml\\n  front_door:\\n    ..."
        }
      ]
    }
    ```

    **To use a discovered camera:**
    1. Adjust the `rtsp_url` to include your camera's username and password.
    2. Paste the `config_yaml` under the `cameras:` section in `/config/config.yml`.
    3. Restart Cognitica.ai (Frigate).
    """
    try:
        cameras = discover_onvif_cameras(timeout=timeout, interface_ip=interface_ip)
        return JSONResponse(
            content={
                "count": len(cameras),
                "cameras": cameras,
                "message": (
                    f"Scan complete. {len(cameras)} ONVIF camera(s) found."
                    if cameras
                    else "No ONVIF cameras found. Make sure cameras are on the same subnet and ONVIF is enabled."
                ),
            }
        )
    except Exception as e:
        logger.error(f"Camera discovery failed: {e}")
        return JSONResponse(
            status_code=500,
            content={"error": str(e), "count": 0, "cameras": []},
        )
