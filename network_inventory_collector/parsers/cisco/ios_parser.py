"""
Parser for Cisco IOS and IOS-XE devices.
"""

import re


def parse_cisco_ios(outputs: dict) -> dict:
    """Parse Cisco IOS output"""
    info = {}
    
    # Parse show version
    version_output = outputs.get('version', '')
    
    # Hostname
    hostname_match = re.search(r'(\S+)\s+uptime is', version_output)
    if hostname_match:
        info['hostname'] = hostname_match.group(1)
    
    # Model
    model_match = re.search(r'[Cc]isco\s+(\S+).*memory', version_output)
    if not model_match:
        model_match = re.search(r'[Mm]odel\s+[Nn]umber\s*:\s*(\S+)', version_output)
    if model_match:
        info['model'] = model_match.group(1)
    
    # Firmware version
    version_match = re.search(r'Version\s+([\d\.\(\)a-zA-Z]+)', version_output)
    if version_match:
        info['firmware_version'] = version_match.group(1)
    
    # Uptime
    uptime_match = re.search(r'uptime is\s+(.+)', version_output)
    if uptime_match:
        info['uptime'] = uptime_match.group(1).strip()
    
    # Serial number from show inventory
    inventory_output = outputs.get('inventory', '')
    serial_match = re.search(r'SN:\s*(\S+)', inventory_output)
    if serial_match:
        info['serial_number'] = serial_match.group(1)
    
    # CPU
    cpu_output = outputs.get('cpu', '')
    cpu_match = re.search(r'CPU utilization.*?(\d+)%.*?(\d+)%.*?(\d+)%', cpu_output)
    if cpu_match:
        info['cpu_usage'] = f"{cpu_match.group(1)}% (5sec), {cpu_match.group(2)}% (1min), {cpu_match.group(3)}% (5min)"
    else:
        cpu_match = re.search(r'(\d+)%\s*CPU', cpu_output)
        if cpu_match:
            info['cpu_usage'] = f"{cpu_match.group(1)}%"
    
    # Memory
    memory_output = outputs.get('memory', '')
    mem_match = re.search(r'Processor\s+\S+\s+(\d+)\s+(\d+)\s+(\d+)', memory_output)
    if mem_match:
        total = int(mem_match.group(1))
        used = int(mem_match.group(2))
        free = int(mem_match.group(3))
        percent = round((used / total) * 100, 1) if total > 0 else 0
        info['memory_total'] = f"{total:,} bytes"
        info['memory_used'] = f"{used:,} bytes"
        info['memory_percent'] = f"{percent}%"
    
    return info
