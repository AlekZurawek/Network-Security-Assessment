"""
Parser for Dell OS10 (SmartFabric OS10) devices.
"""

import re


def parse_dell_os10(outputs: dict) -> dict:
    """Parse Dell OS10 (SmartFabric OS10) output"""
    info = {}
    
    version_output = outputs.get('version', '')
    
    # Hostname
    hostname_output = outputs.get('hostname', '')
    hostname_match = re.search(r'hostname\s+(\S+)', hostname_output)
    if not hostname_match:
        hostname_match = re.search(r'System Name:\s*(\S+)', version_output)
    if hostname_match:
        info['hostname'] = hostname_match.group(1)
    
    # Model / System Type
    model_match = re.search(r'System Type:\s*(\S+)', version_output)
    if not model_match:
        model_match = re.search(r'Platform:\s*(\S+)', version_output)
    if model_match:
        info['model'] = model_match.group(1)
    
    # Version - OS10 shows "OS Version: 10.x.x.x"
    version_match = re.search(r'OS Version:\s*([\d\.]+)', version_output)
    if not version_match:
        version_match = re.search(r'Software Version:\s*(\S+)', version_output)
    if version_match:
        info['firmware_version'] = version_match.group(1)
    
    # Serial number from inventory
    inventory_output = outputs.get('inventory', '')
    serial_match = re.search(r'Service Tag:\s*(\S+)', inventory_output)
    if not serial_match:
        serial_match = re.search(r'Serial Number:\s*(\S+)', inventory_output)
    if serial_match:
        info['serial_number'] = serial_match.group(1)
    
    # Uptime
    uptime_match = re.search(r'Up Time:\s*(.+)', version_output)
    if uptime_match:
        info['uptime'] = uptime_match.group(1).strip()
    
    return info
