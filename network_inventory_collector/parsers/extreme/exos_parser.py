"""
Parser for Extreme Networks ExtremeXOS (EXOS) devices.
"""

import re


def parse_extreme_exos(outputs: dict) -> dict:
    """Parse Extreme Networks ExtremeXOS (EXOS) output"""
    info = {}
    
    version_output = outputs.get('version', '')
    switch_output = outputs.get('inventory', '')  # show switch
    
    # Hostname - from show switch
    hostname_match = re.search(r'SysName:\s*(\S+)', switch_output)
    if not hostname_match:
        hostname_match = re.search(r'System Name:\s*(\S+)', version_output)
    if hostname_match:
        info['hostname'] = hostname_match.group(1)
    
    # Model - EXOS shows "Switch : x440-24p"
    model_match = re.search(r'Switch\s*:\s*(\S+)', switch_output)
    if not model_match:
        model_match = re.search(r'System Type:\s*(\S+)', version_output)
    if not model_match:
        # Try to get X-series model
        model_match = re.search(r'(X[4-8]\d{2}\S*)', version_output)
    if model_match:
        info['model'] = model_match.group(1)
    
    # Version - EXOS shows "ExtremeXOS version x.x.x"
    version_match = re.search(r'ExtremeXOS version\s+(\S+)', version_output)
    if not version_match:
        version_match = re.search(r'Image\s*:\s*ExtremeXOS\s*version\s*(\S+)', version_output)
    if not version_match:
        version_match = re.search(r'Switch Engine\s+version\s+(\S+)', version_output)
    if version_match:
        info['firmware_version'] = version_match.group(1)
    
    # Serial number from show switch
    serial_match = re.search(r'Serial\s*#:\s*(\S+)', switch_output)
    if not serial_match:
        serial_match = re.search(r'System Serial Number:\s*(\S+)', version_output)
    if serial_match:
        info['serial_number'] = serial_match.group(1)
    
    # Uptime from show switch
    uptime_match = re.search(r'System Up Time:\s*(.+)', switch_output)
    if not uptime_match:
        uptime_match = re.search(r'[Uu]ptime:\s*(.+)', version_output)
    if uptime_match:
        info['uptime'] = uptime_match.group(1).strip()
    
    # CPU from show cpu-monitoring
    cpu_output = outputs.get('cpu', '')
    cpu_match = re.search(r'Total CPU Utilization.*?(\d+)%', cpu_output)
    if not cpu_match:
        cpu_match = re.search(r'CPU\s+(\d+)%', cpu_output)
    if cpu_match:
        info['cpu_usage'] = f"{cpu_match.group(1)}%"
    
    # Memory
    memory_output = outputs.get('memory', '')
    total_match = re.search(r'System Memory Information.*?Total DRAM.*?(\d+)', memory_output, re.DOTALL)
    if not total_match:
        total_match = re.search(r'Total Memory:\s*(\d+)', memory_output)
    free_match = re.search(r'Free:\s*(\d+)', memory_output)
    if total_match:
        total = int(total_match.group(1))
        info['memory_total'] = f"{total:,} KB"
        if free_match:
            free = int(free_match.group(1))
            used = total - free
            percent = round((used / total) * 100, 1) if total > 0 else 0
            info['memory_used'] = f"{used:,} KB"
            info['memory_percent'] = f"{percent}%"
    
    return info
