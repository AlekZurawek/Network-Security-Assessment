"""
Parser for Arista EOS devices.
"""

import re


def parse_arista_eos(outputs: dict) -> dict:
    """Parse Arista EOS output"""
    info = {}
    
    version_output = outputs.get('version', '')
    
    # Hostname
    hostname_output = outputs.get('hostname', '')
    if hostname_output:
        info['hostname'] = hostname_output.strip()
    
    # Model
    model_match = re.search(r'Arista\s+(\S+)', version_output)
    if model_match:
        info['model'] = model_match.group(1)
    
    # Version
    version_match = re.search(r'Software image version:\s*(\S+)', version_output)
    if version_match:
        info['firmware_version'] = version_match.group(1)
    
    # Uptime
    uptime_match = re.search(r'Uptime:\s*(.+)', version_output)
    if uptime_match:
        info['uptime'] = uptime_match.group(1).strip()
    
    # Serial number from inventory
    inventory_output = outputs.get('inventory', '')
    serial_match = re.search(r'Serial Number:\s*(\S+)', inventory_output)
    if serial_match:
        info['serial_number'] = serial_match.group(1)
    
    # Memory
    mem_match = re.search(r'Total memory:\s+(\d+)\s+kB', version_output)
    if mem_match:
        info['memory_total'] = f"{int(mem_match.group(1)):,} KB"
    
    free_match = re.search(r'Free memory:\s+(\d+)\s+kB', version_output)
    if free_match and mem_match:
        total = int(mem_match.group(1))
        free = int(free_match.group(1))
        used = total - free
        percent = round((used / total) * 100, 1) if total > 0 else 0
        info['memory_used'] = f"{used:,} KB"
        info['memory_percent'] = f"{percent}%"
    
    return info
