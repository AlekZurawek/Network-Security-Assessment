"""
Parser for Cisco ASA devices.
Uses similar parsing to IOS with some ASA-specific adjustments.
"""

import re
from .ios_parser import parse_cisco_ios


def parse_cisco_asa(outputs: dict) -> dict:
    """Parse Cisco ASA output - similar to IOS with some differences"""
    # Start with IOS parser as base
    info = parse_cisco_ios(outputs)
    
    version_output = outputs.get('version', '')
    
    # ASA-specific hostname parsing
    if 'hostname' not in info or info['hostname'] == 'Unknown':
        hostname_match = re.search(r'hostname\s+(\S+)', version_output)
        if hostname_match:
            info['hostname'] = hostname_match.group(1)
    
    # ASA-specific version parsing
    version_match = re.search(r'ASA Version\s+(\S+)', version_output)
    if version_match:
        info['firmware_version'] = version_match.group(1)
    
    # ASA model
    model_match = re.search(r'Hardware:\s*(\S+)', version_output)
    if model_match:
        info['model'] = model_match.group(1)
    
    return info
