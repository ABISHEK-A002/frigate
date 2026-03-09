"""
ONVIF / WS-Discovery camera scanner.

Usage example:
    from frigate.util.camera_discovery import discover_onvif_cameras
    cameras = discover_onvif_cameras(timeout=5)

Returns a list of dicts, each with:
    - ip          : camera IP address (str)
    - name        : device hostname / model if discoverable, else the IP
    - onvif_url   : the ONVIF device endpoint
    - rtsp_url    : best-guess RTSP URL (requires credentials to confirm)
    - config_yaml : ready-to-paste Frigate camera config snippet
"""

import logging
import socket
import struct
import threading
import uuid
from typing import Optional

logger = logging.getLogger(__name__)

# WS-Discovery multicast parameters (ONVIF standard)
WS_DISCOVERY_MULTICAST_IP = "239.255.255.250"
WS_DISCOVERY_PORT = 3702
WS_DISCOVERY_TIMEOUT = 5  # seconds

# WS-Discovery probe message (Find ONVIF network video devices)
WS_PROBE_MSG = """\
<?xml version="1.0" encoding="UTF-8"?>
<e:Envelope
    xmlns:e="http://www.w3.org/2003/05/soap-envelope"
    xmlns:w="http://schemas.xmlsoap.org/ws/2004/08/addressing"
    xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery"
    xmlns:dn="http://www.onvif.org/ver10/network/wsdl">
  <e:Header>
    <w:MessageID>uuid:{msg_id}</w:MessageID>
    <w:To>urn:schemas-xmlsoap-org:ws:2005:04:discovery</w:To>
    <w:Action>http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</w:Action>
  </e:Header>
  <e:Body>
    <d:Probe>
      <d:Types>dn:NetworkVideoTransmitter</d:Types>
    </d:Probe>
  </e:Body>
</e:Envelope>"""


def discover_onvif_cameras(
    timeout: int = WS_DISCOVERY_TIMEOUT,
    interface_ip: Optional[str] = None,
) -> list[dict]:
    """
    Broadcast a WS-Discovery ONVIF Probe and collect responses.

    Args:
        timeout: seconds to wait for responses (default 5)
        interface_ip: bind to a specific local network interface IP.
                      If None, the OS selects automatically.

    Returns:
        List of dicts with keys: ip, name, onvif_url, rtsp_url, config_yaml
    """
    results: list[dict] = []
    seen_ips: set[str] = set()
    lock = threading.Lock()

    msg_id = str(uuid.uuid4())
    probe = WS_PROBE_MSG.format(msg_id=msg_id).encode("utf-8")

    # UDP socket for multicast
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 4)
    sock.settimeout(timeout)

    if interface_ip:
        sock.setsockopt(
            socket.IPPROTO_IP,
            socket.IP_MULTICAST_IF,
            socket.inet_aton(interface_ip),
        )

    try:
        sock.sendto(probe, (WS_DISCOVERY_MULTICAST_IP, WS_DISCOVERY_PORT))
        logger.info("WS-Discovery probe sent, waiting for responses...")

        while True:
            try:
                data, addr = sock.recvfrom(65535)
                camera_ip = addr[0]

                with lock:
                    if camera_ip in seen_ips:
                        continue
                    seen_ips.add(camera_ip)

                entry = _parse_probe_response(data, camera_ip)
                if entry:
                    results.append(entry)
                    logger.info(f"Discovered ONVIF camera at {camera_ip}")

            except socket.timeout:
                break
            except Exception as e:
                logger.debug(f"WS-Discovery read error: {e}")

    except Exception as e:
        logger.warning(f"WS-Discovery failed: {e}")
    finally:
        sock.close()

    logger.info(f"WS-Discovery complete. Found {len(results)} camera(s).")
    return results


def _parse_probe_response(data: bytes, ip: str) -> Optional[dict]:
    """Parse raw WS-Discovery ProbeMatch response and build camera entry."""
    try:
        text = data.decode("utf-8", errors="ignore")

        # Extract XAddrs (device endpoint URL)
        onvif_url = ip  # fallback
        if "<d:XAddrs>" in text and "</d:XAddrs>" in text:
            start = text.index("<d:XAddrs>") + len("<d:XAddrs>")
            end = text.index("</d:XAddrs>")
            xaddrs = text[start:end].strip().split()
            if xaddrs:
                onvif_url = xaddrs[0]

        # Derive hostname/name from IP (reverse DNS, best effort)
        cam_name = _sanitize_camera_name(ip)
        try:
            hostname = socket.gethostbyaddr(ip)[0]
            cam_name = _sanitize_camera_name(hostname.split(".")[0])
        except Exception:
            pass

        # Best-guess RTSP stream URL (user needs to fill credentials)
        rtsp_url = f"rtsp://USER:PASSWORD@{ip}:554/stream1"

        config_yaml = _build_config_yaml(cam_name, rtsp_url)

        return {
            "ip": ip,
            "name": cam_name,
            "onvif_url": onvif_url,
            "rtsp_url": rtsp_url,
            "config_yaml": config_yaml,
        }
    except Exception as e:
        logger.debug(f"Failed to parse probe response from {ip}: {e}")
        return None


def _sanitize_camera_name(raw: str) -> str:
    """Convert IP or hostname into a valid Frigate camera name (alphanumeric + underscore)."""
    import re
    name = re.sub(r"[^a-zA-Z0-9_]", "_", raw)
    # Ensure it doesn't start with a digit
    if name and name[0].isdigit():
        name = "cam_" + name
    return name[:20] or "unknown_camera"


def _build_config_yaml(name: str, rtsp_url: str) -> str:
    """Build a ready-to-paste Frigate camera config YAML snippet."""
    return f"""# Add this under the 'cameras:' section in your config.yml
  {name}:
    ffmpeg:
      inputs:
        - path: {rtsp_url}
          roles:
            - detect
            - record
    detect:
      enabled: true
      width: 1280
      height: 720
      fps: 5
    record:
      enabled: true
      retain:
        days: 7
        mode: motion
"""
