"""
Parser for Juniper JunOS devices.
"""

import re


def parse_juniper_junos(outputs: dict) -> dict:
    """Parse Juniper JunOS output"""
    info = {}
    
    version_output = outputs.get('version', '')
    
    # Hostname
    hostname_output = outputs.get('hostname', '')
    if hostname_output:
        hostname_match = re.search(r'host-name\s+(\S+)', hostname_output)
        if hostname_match:
            info['hostname'] = hostname_match.group(1).strip(';')
    
    # Model
    model_match = re.search(r'Model:\s*(\S+)', version_output)
    if model_match:
        info['model'] = model_match.group(1)
    
    # Version
    version_match = re.search(r'Junos:\s*(\S+)', version_output)
    if version_match:
        info['firmware_version'] = version_match.group(1)
    
    # Serial from inventory
    inventory_output = outputs.get('inventory', '')
    serial_match = re.search(r'Serial number:\s*(\S+)', inventory_output)
    if serial_match:
        info['serial_number'] = serial_match.group(1)
    
    # CPU and Memory from routing-engine
    re_output = outputs.get('cpu', '')
    cpu_match = re.search(r'CPU utilization:\s*(\d+)\s*percent', re_output)
    if cpu_match:
        info['cpu_usage'] = f"{cpu_match.group(1)}%"
    
    mem_match = re.search(r'Memory utilization:\s*(\d+)\s*percent', re_output)
    if mem_match:
        info['memory_percent'] = f"{mem_match.group(1)}%"
    
    return info
