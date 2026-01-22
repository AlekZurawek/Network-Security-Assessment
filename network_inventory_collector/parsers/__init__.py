"""
Output parsers for different network device vendors.
"""

from .cisco import (
    parse_cisco_ios,
    parse_cisco_nxos,
    parse_cisco_asa,
    parse_cisco_ftd,
    parse_cisco_wlc,
)
from .arista import parse_arista_eos
from .juniper import parse_juniper_junos
from .hp import parse_hp_procurve
from .paloalto import parse_paloalto_panos
from .fortinet import parse_fortinet
from .dell import parse_dell_os10, parse_dell_os9
from .ruckus import parse_ruckus_fastiron
from .extreme import parse_extreme_exos
from .ubiquiti import (
    parse_ubiquiti_edgeswitch,
    parse_ubiquiti_edgerouter,
    parse_ubiquiti_unifiswitch,
    parse_ubiquiti_unifi_ap,
)


class OutputParser:
    """Parse command output to extract inventory information"""
    
    # Parser mapping
    PARSERS = {
        'cisco_ios': parse_cisco_ios,
        'cisco_nxos': parse_cisco_nxos,
        'cisco_asa': parse_cisco_asa,  # ASA uses similar parsing to IOS
        'cisco_ftd': parse_cisco_ftd,
        'cisco_wlc': parse_cisco_wlc,
        'cisco_wlc_ssh': parse_cisco_wlc,
        'arista_eos': parse_arista_eos,
        'juniper_junos': parse_juniper_junos,
        'hp_procurve': parse_hp_procurve,
        'paloalto_panos': parse_paloalto_panos,
        'fortinet': parse_fortinet,
        'dell_os10': parse_dell_os10,
        'dell_os9': parse_dell_os9,
        'ruckus_fastiron': parse_ruckus_fastiron,
        'extreme_exos': parse_extreme_exos,
        'ubiquiti_edgeswitch': parse_ubiquiti_edgeswitch,
        'ubiquiti_edgerouter': parse_ubiquiti_edgerouter,
        'ubiquiti_unifiswitch': parse_ubiquiti_unifiswitch,
        'ubiquiti_unifi_ap': parse_ubiquiti_unifi_ap,
    }
    
    @classmethod
    def parse(cls, vendor: str, outputs: dict) -> dict:
        """Route to appropriate parser based on vendor"""
        parser = cls.PARSERS.get(vendor, parse_cisco_ios)
        return parser(outputs)


__all__ = [
    'OutputParser',
    'parse_cisco_ios',
    'parse_cisco_nxos',
    'parse_cisco_asa',
    'parse_cisco_ftd',
    'parse_cisco_wlc',
    'parse_arista_eos',
    'parse_juniper_junos',
    'parse_hp_procurve',
    'parse_paloalto_panos',
    'parse_fortinet',
    'parse_dell_os10',
    'parse_dell_os9',
    'parse_ruckus_fastiron',
    'parse_extreme_exos',
    'parse_ubiquiti_edgeswitch',
    'parse_ubiquiti_edgerouter',
    'parse_ubiquiti_unifiswitch',
    'parse_ubiquiti_unifi_ap',
]
