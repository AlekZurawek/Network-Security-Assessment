"""
Device categorization based on model, vendor, hostname, and version output.
"""

import re
import logging

logger = logging.getLogger(__name__)


class DeviceCategorizer:
    """Categorize devices as Router, Switch, Access Point, WLC, Firewall, or Uncategorized"""
    
    # Device category patterns (ordered from most specific to least)
    CATEGORY_PATTERNS = {
        'WLC': [
            # Cisco Wireless LAN Controllers
            r'AIR-CT\d+',       # AIR-CT5520
            r'C9800',           # C9800-40
            r'3504',            # Cisco 3504 WLC
            r'5520',
            r'8540',
            r'vWLC',
            r'Wireless LAN Controller',
            r'AireOS',
            r'CAPWAP',
        ],
        'Access Point': [
            # Cisco APs
            r'AIR-AP\d+',       # AIR-AP1815
            r'AIR-CAP\d+',
            r'C9120',           # Catalyst 9120
            r'C9130',
            r'C9115',
            r'C9117',
            # Aruba APs
            r'AP-\d{3}',
            r'IAP-\d{3}',
            # Meraki APs
            r'MR\d+',
            r'CW9\d+',
            # Ruckus APs
            r'R\d{3}',
            # Ubiquiti UniFi APs
            r'UAP-',            # UAP-AC-PRO, UAP-AC-LR
            r'U6-',             # U6-Lite, U6-Pro, U6-LR
            r'U7-',             # U7 series
            r'UniFi.*AP',
            # Generic
            r'[Aa]ccess [Pp]oint',
            r'\bAP\b',
        ],
        'Firewall': [
            # Cisco ASA/FTD
            r'ASA\d+',          # ASA5520
            r'ASAv',
            r'Firepower',
            r'FTD',
            r'NGFW',
            r'Threat Defense',
            # Palo Alto
            r'PA-\d+',
            r'VM-\d+',
            # Fortinet
            r'FortiGate',
            r'FG-\d+',
            r'FGT',
            # Check Point
            r'Check Point',
            # Meraki
            r'MX\d+',
            r'Z\d+',            # Z1, Z3
            # Generic
            r'[Ff]irewall',
            r'[Ss]ecurity [Aa]ppliance',
        ],
        'Switch': [
            # Cisco Switches
            r'C9200',            # Catalyst 9200
            r'C9300',            # Catalyst 9300
            r'C9400',            # Catalyst 9400
            r'C9500',            # Catalyst 9500
            r'C9600',            # Catalyst 9600
            r'C3850',            # Catalyst 3850
            r'C3650',            # Catalyst 3650
            r'C2960',            # Catalyst 2960
            r'C3750',            # Catalyst 3750
            r'C6800',            # Catalyst 6800
            r'C6500',            # Catalyst 6500
            r'C4500',            # Catalyst 4500
            r'WS-C\d+',          # Catalyst WS-C3750, WS-C2960
            r'Nexus',            # Nexus switches
            r'N\d[Kk]-',         # N9K-, N7K-, N5K-
            r'N9K',
            r'N7K',
            r'N5K',
            r'N3K',
            r'NX-OS',
            r'IE-\d+',           # Industrial switches
            r'CBS\d+',           # CBS series
            r'SF\d+',            # Small business switches
            r'SG\d+',            # Small business switches
            # Arista Switches
            r'DCS-\d+',          # Arista DCS
            r'720[0-9]',         # Arista 7200 series
            r'705[0-9]',         # Arista 7050 series
            r'715[0-9]',
            r'725[0-9]',
            r'730[0-9]',
            r'750[0-9]',
            # HP/Aruba Switches
            r'ProCurve',
            r'Aruba.*Switch',
            r'J\d{4}A',          # HP ProCurve model numbers
            # Juniper Switches
            r'EX\d+',            # EX series
            r'QFX\d+',           # QFX series
            # Dell EMC Switches (OS9/OS10)
            r'S[3-6]\d{3}',      # S3048, S4048, S5048, S6010, etc.
            r'N[1-3]\d{3}',      # N1148, N2048, N3048, etc.
            r'Z\d{4}',           # Z9100, Z9264, Z9332, etc.
            r'MX[57]108',        # MXL blade switches
            r'C9010',            # C9010 modular switch
            r'PowerSwitch',      # Dell PowerSwitch branding
            # Ruckus/Brocade ICX Switches
            r'ICX\s*\d+',        # ICX 7150, ICX 7250, ICX 7450, etc.
            r'ICX\d+',           # ICX7150, ICX7250, etc.
            r'FCX\d+',           # FCX series
            r'FastIron',
            # Extreme Networks Switches
            r'X[4-8]\d{2}',      # X440, X450, X460, X670, X870
            r'X[4-8]\d{3}',      # X4600, etc.
            r'Summit',           # Summit series
            r'ExtremeSwitching',
            r'5[0-9]{3}',        # 5000 series (when combined with Extreme)
            # Ubiquiti EdgeSwitch / UniFi Switch
            r'EdgeSwitch',
            r'ES-\d+',           # ES-24, ES-48, etc.
            r'USW-',             # USW-24, USW-48, etc.
            r'US-\d+',           # US-24, US-48, etc.
            r'UniFi.*Switch',
            # Generic
            r'[Ss]witch',
            r'L2.*[Ss]witch',
            r'L3.*[Ss]witch',
        ],
        'Router': [
            # Cisco Routers - check AFTER switches to avoid false matches
            r'ISR\d+',           # ISR 4000, ISR 1000, etc.
            r'ISR-',
            r'ASR\d+',           # ASR 1000, ASR 9000
            r'ASR-',
            r'CSR\d+',           # CSR 1000v
            r'C1[01]\d{2}',      # C1111, C1117, etc. (ISR 1000 series)
            r'C8[0-9]{3}',       # C8200, C8300, etc. (Catalyst 8000 routers)
            r'CISCO\d{4}',       # CISCO2911, CISCO1921
            r'NCS\d+',           # NCS 5500
            r'CRS-',             # CRS routers
            # Juniper Routers
            r'MX\d+',            # MX series
            r'PTX\d+',           # PTX series
            r'ACX\d+',           # ACX series
            # Arista Routers
            r'7280R',            # Arista routing
            r'7500R',
            # Ubiquiti EdgeRouters
            r'EdgeRouter',
            r'ER-\d+',           # ER-4, ER-8, etc.
            r'ERLite',
            r'ERPoe',
            r'ERPro',
            # Generic
            r'[Rr]outer',
            r'[Gg]ateway',
        ],
    }
    
    # Vendor-based hints (if no model match)
    VENDOR_CATEGORY_HINTS = {
        'cisco_asa': 'Firewall',
        'cisco_ftd': 'Firewall',
        'cisco_wlc': 'WLC',
        'cisco_wlc_ssh': 'WLC',
        'paloalto_panos': 'Firewall',
        'fortinet': 'Firewall',
        'dell_os10': 'Switch',
        'dell_os9': 'Switch',
        'ruckus_fastiron': 'Switch',
        'extreme_exos': 'Switch',
        'ubiquiti_edgeswitch': 'Switch',
        'ubiquiti_edgerouter': 'Router',
        'ubiquiti_unifiswitch': 'Switch',
        'ubiquiti_unifi_ap': 'Access Point',
    }
    
    @classmethod
    def categorize(cls, model: str, vendor: str, hostname: str, version_output: str = "") -> str:
        """
        Categorize device based on model, vendor, hostname, and version output.
        Returns: Router, Switch, Access Point, WLC, Firewall, or Uncategorized
        """
        # Combine all available info for matching (handle None values)
        model = model or ''
        hostname = hostname or ''
        version_output = version_output or ''
        search_text = f"{model} {hostname} {version_output}".upper()
        
        # Check categories in specific order (more specific categories first)
        # Order: WLC, Access Point, Firewall, Switch, Router
        check_order = ['WLC', 'Access Point', 'Firewall', 'Switch', 'Router']
        
        # Check model patterns first (most reliable)
        for category in check_order:
            patterns = cls.CATEGORY_PATTERNS.get(category, [])
            for pattern in patterns:
                if re.search(pattern, model, re.IGNORECASE):
                    return category
        
        # Check version output for additional context
        for category in check_order:
            patterns = cls.CATEGORY_PATTERNS.get(category, [])
            for pattern in patterns:
                if re.search(pattern, search_text, re.IGNORECASE):
                    return category
        
        # Check vendor-based hints
        if vendor in cls.VENDOR_CATEGORY_HINTS:
            return cls.VENDOR_CATEGORY_HINTS[vendor]
        
        # Check hostname patterns as last resort
        hostname_lower = (hostname or '').lower()
        if any(x in hostname_lower for x in ['rtr', 'router', 'gw', 'gateway']):
            return 'Router'
        if any(x in hostname_lower for x in ['sw', 'switch']):
            return 'Switch'
        if any(x in hostname_lower for x in ['ap-', 'ap_', 'wap']):
            return 'Access Point'
        if any(x in hostname_lower for x in ['wlc', 'wlan', 'wifi-ctrl']):
            return 'WLC'
        if any(x in hostname_lower for x in ['fw', 'firewall', 'asa', 'palo']):
            return 'Firewall'
        
        return 'Uncategorized'
