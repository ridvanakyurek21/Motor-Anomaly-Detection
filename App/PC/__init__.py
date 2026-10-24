"""Motor Monitoring API v1 PC client; importing does not open hardware."""

from .device_client import DeviceClient, CommandError

__all__ = ["DeviceClient", "CommandError"]
