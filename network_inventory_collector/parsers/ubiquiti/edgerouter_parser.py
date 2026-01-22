"""
Parser for Ubiquiti EdgeRouter (EdgeOS) devices.
"""

import re


def parse_ubiquiti_edgerouter(outputs: dict) -> dict:
    """Parse Ubiquiti EdgeRouter (EdgeOS) output"""
    info = {}
    
    version_output = outputs.get('version', '')
    
    # Hostname
    hostname_output = outputs.get('hostname', '')
    if hostname_output:
        info['hostname'] = hostname_output.strip()
    
    # Model - EdgeRouter shows "HW model:"
    model_match = re.search(r'HW model:\s*(\S+)', version_output)
    if not model_match:
        model_match = re.search(r'Hardware model:\s*(\S+)', version_output)
    if model_match:
        info['model'] = model_match.group(1)
    
    # Version - EdgeRouter shows "Version:"
    version_match = re.search(r'Version:\s*(\S+)', version_output)
    if version_match:
        info['firmware_version'] = version_match.group(1)
    
    # Serial number
    serial_match = re.search(r'HW S/N:\s*(\S+)', version_output)
    if not serial_match:
        serial_match = re.search(r'Serial Number:\s*(\S+)', version_output)
    if serial_match:
        info['serial_number'] = serial_match.group(1)
    
    # Uptime
    uptime_match = re.search(r'Uptime:\s*(.+)', version_output)
    if uptime_match:
        info['uptime'] = uptime_match.group(1).strip()
    
    # CPU from show system cpu
    cpu_output = outputs.get('cpu', '')
    cpu_match = re.search(r'(\d+)%\s+us', cpu_output)  # User CPU
    if cpu_match:
        info['cpu_usage'] = f"{cpu_match.group(1)}% user"
    
    # Memory from show system memory
    memory_output = outputs.get('memory', '')
    total_match = re.search(r'Total:\s*([\d\.]+)\s*([KMG]?)', memory_output)
    free_match = re.search(r'Free:\s*([\d\.]+)\s*([KMG]?)', memory_output)
    if total_match:
        total_val = float(total_match.group(1))
        total_unit = total_match.group(2) or 'K'
        info['memory_total'] = f"{total_val} {total_unit}B"
        if free_match:
            free_val = float(free_match.group(1))
            used = total_val - free_val
            percent = round((used / total_val) * 100, 1) if total_val > 0 else 0
            info['memory_used'] = f"{used} {total_unit}B"
            info['memory_percent'] = f"{percent}%"
    
    return info
