"""
Data models for network device inventory collection.
"""

from dataclasses import dataclass


@dataclass
class DeviceInfo:
    """Data class to store device inventory information"""
    ip_address: str
    hostname: str = "Unknown"
    vendor: str = "Unknown"
    model: str = "Unknown"
    serial_number: str = "Unknown"
    firmware_version: str = "Unknown"
    cpu_usage: str = "N/A"
    memory_total: str = "N/A"
    memory_used: str = "N/A"
    memory_percent: str = "N/A"
    uptime: str = "N/A"
    device_category: str = "Uncategorized"  # Router, Switch, Access Point, WLC, Firewall, Uncategorized
    reachable: str = "Unknown"  # Yes, No - can we reach the device?
    login_status: str = "Pending"  # Success, Auth Failed, N/A
    enable_status: str = "Pending"  # Success, Failed, N/A, Not Required
    config_pull_status: str = "Pending"  # Success, Partial, Failed, N/A
    show_tech_status: str = "Pending"  # Success, Failed, N/A
    status: str = "Pending"  # Overall: Success, Partial, Failed
    error_message: str = ""
    collection_time: str = ""


@dataclass
class APIDeviceInfo:
    """Data class for API-collected device information"""
    source: str = ""  # "Catalyst Center", "Meraki", "Mist"
    device_id: str = ""
    hostname: str = "Unknown"
    ip_address: str = ""
    mac_address: str = ""
    serial_number: str = "Unknown"
    model: str = "Unknown"
    firmware_version: str = "Unknown"
    device_type: str = "Unknown"  # switch, router, wireless, etc.
    status: str = "Unknown"  # online, offline, alerting
    site: str = ""  # Site/Location/Network name
    tags: str = ""  # Tags/Labels
    uptime: str = "N/A"
    last_seen: str = ""
    network_id: str = ""  # For Meraki/Mist org structure
    extra_info: str = ""  # Additional platform-specific info
    collection_time: str = ""
    error_message: str = ""
