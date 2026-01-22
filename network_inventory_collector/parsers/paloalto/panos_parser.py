"""
Parser for Palo Alto PAN-OS devices.
"""

import re


def parse_paloalto_panos(outputs: dict) -> dict:
    """Parse Palo Alto PAN-OS output"""
    info = {}
    
    sysinfo = outputs.get('version', '')
    
    # Hostname
    hostname_match = re.search(r'hostname:\s*(\S+)', sysinfo)
    if hostname_match:
        info['hostname'] = hostname_match.group(1)
    
    # Model
    model_match = re.search(r'model:\s*(\S+)', sysinfo)
    if model_match:
        info['model'] = model_match.group(1)
    
    # Version
    version_match = re.search(r'sw-version:\s*(\S+)', sysinfo)
    if version_match:
        info['firmware_version'] = version_match.group(1)
    
    # Serial
    serial_match = re.search(r'serial:\s*(\S+)', sysinfo)
    if serial_match:
        info['serial_number'] = serial_match.group(1)
    
    # Uptime
    uptime_match = re.search(r'uptime:\s*(.+)', sysinfo)
    if uptime_match:
        info['uptime'] = uptime_match.group(1).strip()
    
    return info
