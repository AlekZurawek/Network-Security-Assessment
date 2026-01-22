"""
Network Device Inventory Collector and Show-Tech Gatherer
=========================================================
Reads IP addresses from Excel, SSHs into devices, collects show-tech output,
and builds an inventory spreadsheet with device details.

Also supports API-based extraction from:
- Cisco Catalyst Center (DNA Center)
- Cisco Meraki Dashboard
- Juniper Mist

Supports: Cisco IOS/IOS-XE/NX-OS/ASA/FTD, Arista EOS, Juniper JunOS, HP/Aruba,
          Palo Alto, Fortinet, Dell OS10/OS9, Ruckus FastIron (ICX), Extreme EXOS,
          Ubiquiti EdgeSwitch/EdgeRouter/UniFi Switch/UniFi AP
"""

__version__ = "2.0.0"
__author__ = "Network Automation Team"

from .models import DeviceInfo, APIDeviceInfo
from .collector import NetworkCollector
from .utils.credentials import read_credentials, APICredentialReader
from .utils.excel_handler import ExcelHandler
from .utils.ip_utils import IPRangeParser, TriedIPManager, IPSessionTracker
from .detection.vendor_detector import VendorDetector
from .detection.device_categorizer import DeviceCategorizer
from .commands.command_sets import CommandSets
from .parsers import OutputParser
from .api_collectors import CatalystCenterCollector, MerakiCollector, MistCollector

__all__ = [
    # Core classes
    'DeviceInfo',
    'APIDeviceInfo', 
    'NetworkCollector',
    # Utilities
    'read_credentials',
    'APICredentialReader',
    'ExcelHandler',
    'IPRangeParser',
    'TriedIPManager',
    'IPSessionTracker',
    # Detection
    'VendorDetector',
    'DeviceCategorizer',
    # Commands & Parsing
    'CommandSets',
    'OutputParser',
    # API Collectors
    'CatalystCenterCollector',
    'MerakiCollector',
    'MistCollector',
]
