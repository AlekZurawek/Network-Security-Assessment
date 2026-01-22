"""
Cisco device output parsers.
"""

from .ios_parser import parse_cisco_ios
from .nxos_parser import parse_cisco_nxos
from .asa_parser import parse_cisco_asa
from .ftd_parser import parse_cisco_ftd
from .wlc_parser import parse_cisco_wlc

__all__ = [
    'parse_cisco_ios',
    'parse_cisco_nxos',
    'parse_cisco_asa',
    'parse_cisco_ftd',
    'parse_cisco_wlc',
]
