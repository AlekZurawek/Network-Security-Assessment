"""
Parser for Ubiquiti EdgeSwitch devices.
"""

import re


def parse_ubiquiti_edgeswitch(outputs: dict) -> dict:
    """Parse Ubiquiti EdgeSwitch output"""
    info = {}
    
    version_output = outputs.get('version', '')
    hardware_output = outputs.get('inventory', '')
    
    # Hostname from show sysinfo
    hostname_output = outputs.get('hostname', '')
    hostname_match = re.search(r'System Name\.+\s*(\S+)', hostname_output)
    if not hostname_match:
        hostname_match = re.search(r'System Name:\s*(\S+)', version_output)
    if hostname_match:
        info['hostname'] = hostname_match.group(1)
    
    # Model - EdgeSwitch shows "Machine Type" or "Machine Model"
    model_match = re.search(r'Machine Model\.+\s*(\S+)', version_output)
    if not model_match:
        model_match = re.search(r'Machine Type\.+\s*(\S+)', version_output)
    if not model_match:
        model_match = re.search(r'System Description\.+\s*(.+)', version_output)
    if model_match:
        info['model'] = model_match.group(1).strip()
    
    # Version - EdgeSwitch shows "Software Version"
    version_match = re.search(r'Software Version\.+\s*(\S+)', version_output)
    if not version_match:
        version_match = re.search(r'Version:\s*(\S+)', version_output)
    if version_match:
        info['firmware_version'] = version_match.group(1)
    
    # Serial number
    serial_match = re.search(r'Serial Number\.+\s*(\S+)', version_output)
    if not serial_match:
        serial_match = re.search(r'Serial Number:\s*(\S+)', hardware_output)
    if serial_match:
        info['serial_number'] = serial_match.group(1)
    
    # Uptime
    uptime_match = re.search(r'[Uu]ptime\.+\s*(.+)', version_output)
    if uptime_match:
        info['uptime'] = uptime_match.group(1).strip()
    
    # CPU
    cpu_output = outputs.get('cpu', '')
    cpu_match = re.search(r'CPU\s+Utilization\.+\s*(\d+)%', cpu_output)
    if not cpu_match:
        cpu_match = re.search(r'(\d+)%.*CPU', cpu_output)
    if cpu_match:
        info['cpu_usage'] = f"{cpu_match.group(1)}%"
    
    # Memory
    memory_output = outputs.get('memory', '')
    total_match = re.search(r'Total Memory\.+\s*(\d+)', memory_output)
    free_match = re.search(r'Free Memory\.+\s*(\d+)', memory_output)
    if total_match and free_match:
        total = int(total_match.group(1))
        free = int(free_match.group(1))
        used = total - free
        percent = round((used / total) * 100, 1) if total > 0 else 0
        info['memory_total'] = f"{total:,} bytes"
        info['memory_used'] = f"{used:,} bytes"
        info['memory_percent'] = f"{percent}%"
    
    return info
