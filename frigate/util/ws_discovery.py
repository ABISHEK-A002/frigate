"""WS-Discovery utility for ONVIF camera auto-discovery on the local network."""

import logging
import re
import socket
import uuid
from typing import Optional
from urllib.parse import urlparse

logger = logging.getLogger(__name__)

# WS-Discovery multicast address and port (ONVIF standard)
WS_DISCOVERY_MULTICAST_ADDR = "239.255.255.250"
WS_DISCOVERY_MULTICAST_PORT = 3702

# ONVIF device type for WS-Discovery
ONVIF_DEVICE_TYPE = "dn:NetworkVideoTransmitter"

# WS-Discovery SOAP probe message template
PROBE_MESSAGE_TEMPLATE = """<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope
    xmlns:soap="http://www.w3.org/2003/05/soap-envelope"
    xmlns:wsa="http://schemas.xmlsoap.org/ws/2004/08/addressing"
    xmlns:wsd="http://schemas.xmlsoap.org/ws/2005/04/discovery"
    xmlns:dn="http://www.onvif.org/ver10/network/wsdl">
    <soap:Header>
        <wsa:Action>http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</wsa:Action>
        <wsa:MessageID>urn:uuid:{message_id}</wsa:MessageID>
        <wsa:To>urn:schemas-xmlsoap-org:ws:2005:04:discovery</wsa:To>
    </soap:Header>
    <soap:Body>
        <wsd:Probe>
            <wsd:Types>dn:NetworkVideoTransmitter</wsd:Types>
        </wsd:Probe>
    </soap:Body>
</soap:Envelope>"""


def _extract_ip_from_xaddrs(xaddrs: str) -> Optional[str]:
    """Extract the IP address from ONVIF XAddrs string."""
    try:
        # XAddrs can contain multiple URLs separated by spaces
        urls = xaddrs.strip().split()
        for url in urls:
            parsed = urlparse(url)
            if parsed.hostname:
                return parsed.hostname
    except Exception:
        pass
    return None


def _extract_port_from_xaddrs(xaddrs: str) -> int:
    """Extract the port from ONVIF XAddrs string. Default to 80."""
    try:
        urls = xaddrs.strip().split()
        for url in urls:
            parsed = urlparse(url)
            if parsed.port:
                return parsed.port
    except Exception:
        pass
    return 80


def _parse_probe_response(response: str) -> Optional[dict]:
    """
    Parse a WS-Discovery ProbeMatch response to extract device information.

    Returns dict with {ip, port, xaddrs, device_type} or None if parsing fails.
    """
    try:
        # Extract XAddrs using regex (avoids XML namespace complexity)
        xaddrs_match = re.search(
            r"<[^>]*XAddrs[^>]*>([^<]+)</[^>]*XAddrs>", response, re.IGNORECASE
        )
        if not xaddrs_match:
            return None

        xaddrs = xaddrs_match.group(1).strip()
        ip = _extract_ip_from_xaddrs(xaddrs)
        if not ip:
            return None

        port = _extract_port_from_xaddrs(xaddrs)

        # Extract device types
        types_match = re.search(
            r"<[^>]*Types[^>]*>([^<]+)</[^>]*Types>", response, re.IGNORECASE
        )
        device_type = types_match.group(1).strip() if types_match else "Unknown"

        # Extract endpoint reference (unique device ID)
        epr_match = re.search(
            r"<[^>]*Address[^>]*>([^<]+)</[^>]*Address>", response, re.IGNORECASE
        )
        endpoint_ref = epr_match.group(1).strip() if epr_match else None

        return {
            "ip": ip,
            "port": port,
            "xaddrs": xaddrs,
            "device_type": device_type,
            "endpoint_ref": endpoint_ref,
        }
    except Exception as e:
        logger.debug(f"Failed to parse probe response: {e}")
        return None


def discover_onvif_devices(timeout: float = 5.0, retries: int = 2) -> list[dict]:
    """
    Discover ONVIF devices on the local network using WS-Discovery.

    Sends a multicast SOAP probe to 239.255.255.250:3702 and collects
    ProbeMatch responses from ONVIF cameras.

    Args:
        timeout: Seconds to wait for responses per attempt.
        retries: Number of probe attempts to maximize discovery.

    Returns:
        List of discovered devices: [{ip, port, xaddrs, device_type, endpoint_ref}]
        Deduplicated by IP address.
    """
    discovered = {}  # keyed by IP for deduplication

    for attempt in range(retries):
        try:
            # Generate unique message ID
            message_id = str(uuid.uuid4())
            probe_message = PROBE_MESSAGE_TEMPLATE.format(message_id=message_id)

            # Create UDP socket
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
            sock.settimeout(timeout)

            # Allow reuse
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

            # Send probe
            sock.sendto(
                probe_message.encode("utf-8"),
                (WS_DISCOVERY_MULTICAST_ADDR, WS_DISCOVERY_MULTICAST_PORT),
            )

            logger.debug(
                f"WS-Discovery probe sent (attempt {attempt + 1}/{retries})"
            )

            # Collect responses
            while True:
                try:
                    data, addr = sock.recvfrom(65535)
                    response = data.decode("utf-8", errors="replace")

                    device = _parse_probe_response(response)
                    if device and device["ip"] not in discovered:
                        discovered[device["ip"]] = device
                        logger.debug(
                            f"Discovered ONVIF device at {device['ip']}:{device['port']}"
                        )
                except socket.timeout:
                    break
                except Exception as e:
                    logger.debug(f"Error receiving WS-Discovery response: {e}")
                    break

            sock.close()

        except Exception as e:
            logger.error(f"WS-Discovery probe failed (attempt {attempt + 1}): {e}")

    devices = list(discovered.values())
    logger.info(f"WS-Discovery found {len(devices)} ONVIF device(s)")
    return devices
