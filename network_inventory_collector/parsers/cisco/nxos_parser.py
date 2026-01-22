"""
Parser for Cisco NX-OS (Nexus) devices.
"""

import re


def parse_cisco_nxos(outputs: dict) -> dict:
    """Parse Cisco NX-OS output"""
    info = {}
    
    version_output = outputs.get('version', '')
    
    # Hostname
    hostname_match = re.search(r'Device name:\s*(\S+)', version_output)
    if hostname_match:
        info['hostname'] = hostname_match.group(1)
    
    # Model
    model_match = re.search(r'Hardware\s+cisco\s+(\S+)', version_output, re.IGNORECASE)
    if model_match:
        info['model'] = model_match.group(1)
    
    # Version
    version_match = re.search(r'NXOS:\s*version\s+(\S+)', version_output, re.IGNORECASE)
    if not version_match:
        version_match = re.search(r'system:\s*version\s+(\S+)', version_output, re.IGNORECASE)
    if version_match:
        info['firmware_version'] = version_match.group(1)
    
    # Uptime
    uptime_match = re.search(r'uptime is\s+(.+)', version_output)
    if uptime_match:
        info['uptime'] = uptime_match.group(1).strip()
    
    # CPU and Memory from show system resources
    resources_output = outputs.get('cpu', '')
    cpu_match = re.search(r'CPU\s+states\s*:\s*([\d\.]+)%\s*user', resources_output)
    if cpu_match:
        info['cpu_usage'] = f"{cpu_match.group(1)}% user"
    
    mem_match = re.search(r'Memory usage:\s*([\d\.]+)%\s*used', resources_output)
    if mem_match:
        info['memory_percent'] = f"{mem_match.group(1)}%"
    
    total_match = re.search(r'(\d+)K\s+total', resources_output)
    used_match = re.search(r'(\d+)K\s+used', resources_output)
    if total_match:
        info['memory_total'] = f"{int(total_match.group(1)):,} KB"
    if used_match:
        info['memory_used'] = f"{int(used_match.group(1)):,} KB"
    
    return info
