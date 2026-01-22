"""
Parser for Cisco Wireless LAN Controllers (WLC/AireOS).
"""

import re


def parse_cisco_wlc(outputs: dict) -> dict:
    """Parse Cisco WLC (AireOS) output"""
    info = {}
    
    sysinfo = outputs.get('version', '')
    
    # Hostname / System Name
    hostname_match = re.search(r'System Name\.+\s*(\S+)', sysinfo)
    if not hostname_match:
        hostname_match = re.search(r'System Name\s*[\.]*\s*(\S+)', sysinfo)
    if hostname_match:
        info['hostname'] = hostname_match.group(1)
    
    # Model / Product Name
    model_match = re.search(r'Product Name\.+\s*(.+)', sysinfo)
    if not model_match:
        model_match = re.search(r'PID\.+\s*(\S+)', sysinfo)
    if not model_match:
        model_match = re.search(r'Machine Model\.+\s*(\S+)', sysinfo)
    if model_match:
        info['model'] = model_match.group(1).strip()
    
    # Firmware version
    version_match = re.search(r'Product Version\.+\s*(\S+)', sysinfo)
    if not version_match:
        version_match = re.search(r'Software Version\.+\s*(\S+)', sysinfo)
    if version_match:
        info['firmware_version'] = version_match.group(1)
    
    # Serial number
    serial_match = re.search(r'Serial Number\.+\s*(\S+)', sysinfo)
    if not serial_match:
        serial_match = re.search(r'Burning MAC Address\.+\s*(\S+)', sysinfo)
    if serial_match:
        info['serial_number'] = serial_match.group(1)
    
    # Uptime
    uptime_match = re.search(r'System Up Time\.+\s*(.+)', sysinfo)
    if uptime_match:
        info['uptime'] = uptime_match.group(1).strip()
    
    # CPU from show cpu
    cpu_output = outputs.get('cpu', '')
    # WLC shows: Current CPU load: X%
    cpu_match = re.search(r'Current CPU.*?(\d+)%', cpu_output, re.IGNORECASE)
    if not cpu_match:
        cpu_match = re.search(r'CPU\s*[Uu]tilization\.+\s*(\d+)%', cpu_output)
    if cpu_match:
        info['cpu_usage'] = f"{cpu_match.group(1)}%"
    
    # Memory from show memory statistics
    memory_output = outputs.get('memory', '')
    total_match = re.search(r'Total\s+System\s+Memory\.+\s*([\d,]+)', memory_output, re.IGNORECASE)
    if not total_match:
        total_match = re.search(r'Total\s+Bytes\.+\s*([\d,]+)', memory_output)
    
    free_match = re.search(r'Free\s+System\s+Memory\.+\s*([\d,]+)', memory_output, re.IGNORECASE)
    if not free_match:
        free_match = re.search(r'Free\s+Bytes\.+\s*([\d,]+)', memory_output)
    
    if total_match:
        total = int(total_match.group(1).replace(',', ''))
        info['memory_total'] = f"{total:,} bytes"
        
        if free_match:
            free = int(free_match.group(1).replace(',', ''))
            used = total - free
            percent = round((used / total) * 100, 1) if total > 0 else 0
            info['memory_used'] = f"{used:,} bytes"
            info['memory_percent'] = f"{percent}%"
    
    return info
