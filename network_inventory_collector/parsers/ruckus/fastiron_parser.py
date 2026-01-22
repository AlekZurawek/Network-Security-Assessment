"""
Parser for Ruckus FastIron (ICX) devices.
"""

import re


def parse_ruckus_fastiron(outputs: dict) -> dict:
    """Parse Ruckus FastIron (ICX) output"""
    info = {}
    
    version_output = outputs.get('version', '')
    
    # Hostname
    hostname_output = outputs.get('hostname', '')
    hostname_match = re.search(r'hostname\s+(\S+)', hostname_output)
    if hostname_match:
        info['hostname'] = hostname_match.group(1)
    
    # Model - FastIron shows "System: ICX7150-C12P"
    model_match = re.search(r'System:\s*(\S+)', version_output)
    if not model_match:
        model_match = re.search(r'Type:\s*(\S+)', version_output)
    if not model_match:
        # Try to get from "ICX" pattern
        model_match = re.search(r'(ICX\d+-?\S*)', version_output)
    if model_match:
        info['model'] = model_match.group(1)
    
    # Version - FastIron shows "SW: Version x.x.x"
    version_match = re.search(r'SW:\s*Version\s*(\S+)', version_output)
    if not version_match:
        version_match = re.search(r'IronWare.*Version\s*(\S+)', version_output)
    if not version_match:
        version_match = re.search(r'Version\s*([\d\.]+[a-zA-Z]*)', version_output)
    if version_match:
        info['firmware_version'] = version_match.group(1)
    
    # Serial number
    serial_match = re.search(r'Serial\s*#:\s*(\S+)', version_output)
    if not serial_match:
        serial_match = re.search(r'System\s+Serial\s+Number:\s*(\S+)', version_output)
    if serial_match:
        info['serial_number'] = serial_match.group(1)
    
    # Uptime
    uptime_match = re.search(r'[Uu]ptime\s+is\s+(.+)', version_output)
    if uptime_match:
        info['uptime'] = uptime_match.group(1).strip()
    
    # CPU from show cpu
    cpu_output = outputs.get('cpu', '')
    cpu_match = re.search(r'(\d+)%.*idle', cpu_output, re.IGNORECASE)
    if cpu_match:
        # Calculate usage from idle
        idle = int(cpu_match.group(1))
        usage = 100 - idle
        info['cpu_usage'] = f"{usage}%"
    else:
        cpu_match = re.search(r'CPU\s+utilization.*?(\d+)%', cpu_output)
        if cpu_match:
            info['cpu_usage'] = f"{cpu_match.group(1)}%"
    
    # Memory
    memory_output = outputs.get('memory', '')
    total_match = re.search(r'Total:\s*(\d+)', memory_output)
    free_match = re.search(r'Free:\s*(\d+)', memory_output)
    if total_match and free_match:
        total = int(total_match.group(1))
        free = int(free_match.group(1))
        used = total - free
        percent = round((used / total) * 100, 1) if total > 0 else 0
        info['memory_total'] = f"{total:,} bytes"
        info['memory_used'] = f"{used:,} bytes"
        info['memory_percent'] = f"{percent}%"
    
    return info
