"""
Ubiquiti device output parsers.
"""

from .edgeswitch_parser import parse_ubiquiti_edgeswitch
from .edgerouter_parser import parse_ubiquiti_edgerouter
from .unifiswitch_parser import parse_ubiquiti_unifiswitch
from .unifi_ap_parser import parse_ubiquiti_unifi_ap

__all__ = [
    'parse_ubiquiti_edgeswitch',
    'parse_ubiquiti_edgerouter',
    'parse_ubiquiti_unifiswitch',
    'parse_ubiquiti_unifi_ap',
]
