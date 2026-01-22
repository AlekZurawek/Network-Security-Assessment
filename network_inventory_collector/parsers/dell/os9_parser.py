"""
Parser for Dell OS9 (Force10 FTOS) devices.
"""

import re


def parse_dell_os9(outputs: dict) -> dict:
    """Parse Dell OS9 (Force10 FTOS) output"""
    info = {}
    
    version_output = outputs.get('version', '')
    
    # Hostname
    hostname_output = outputs.get('hostname', '')
    hostname_match = re.search(r'hostname\s+(\S+)', hostname_output)
    if hostname_match:
        info['hostname'] = hostname_match.group(1)
    
    # Model / System Type
    model_match = re.search(r'System Type:\s*(\S+)', version_output)
    if model_match:
        info['model'] = model_match.group(1)
    
    # Version - Dell OS9 shows "Dell EMC Application Software Version: x.x(x.x)"
    version_match = re.search(r'Application Software Version:\s*(\S+)', version_output)
    if not version_match:
        version_match = re.search(r'Dell.*Software Version:\s*(\S+)', version_output)
    if version_match:
        info['firmware_version'] = version_match.group(1)
    
    # Serial from inventory
    inventory_output = outputs.get('inventory', '')
    serial_match = re.search(r'Service Tag:\s*(\S+)', inventory_output)
    if not serial_match:
        serial_match = re.search(r'SN:\s*(\S+)', inventory_output)
    if serial_match:
        info['serial_number'] = serial_match.group(1)
    
    # Uptime
    uptime_match = re.search(r'uptime is\s+(.+)', version_output)
    if uptime_match:
        info['uptime'] = uptime_match.group(1).strip()
    
    # CPU
    cpu_output = outputs.get('cpu', '')
    cpu_match = re.search(r'CPU\s+utilization.*?(\d+)%', cpu_output)
    if cpu_match:
        info['cpu_usage'] = f"{cpu_match.group(1)}%"
    
    # Memory
    memory_output = outputs.get('memory', '')
    mem_match = re.search(r'Total Memory:\s*(\d+)', memory_output)
    if mem_match:
        info['memory_total'] = f"{int(mem_match.group(1)):,} KB"
    
    return info
