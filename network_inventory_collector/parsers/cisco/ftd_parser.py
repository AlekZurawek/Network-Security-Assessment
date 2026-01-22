"""
Parser for Cisco Firepower Threat Defense (FTD) devices.
"""

import re


def parse_cisco_ftd(outputs: dict) -> dict:
    """Parse Cisco Firepower Threat Defense (FTD) output"""
    info = {}
    
    version_output = outputs.get('version', '')
    hostname_output = outputs.get('hostname', '')
    
    # Hostname - multiple formats to try
    # 1. From "show running-config | include hostname" -> "hostname lon-firepower-01"
    hostname_match = re.search(r'^hostname\s+(\S+)', hostname_output, re.MULTILINE)
    if not hostname_match:
        hostname_match = re.search(r'^hostname\s+(\S+)', version_output, re.MULTILINE)
    # 2. FTD show version shows "---[ hostname ]---" format
    if not hostname_match:
        hostname_match = re.search(r'-+\[\s*([^\]]+)\s*\]-+', version_output)
    # 3. From prompt like "firepower>" or "lon-firepower-01>"
    if not hostname_match:
        hostname_match = re.search(r'^(\S+)>\s*$', version_output, re.MULTILINE)
    # 4. Hostname: xxx format
    if not hostname_match:
        hostname_match = re.search(r'[Hh]ostname[:\s]+(\S+)', version_output)
    if hostname_match:
        hostname = hostname_match.group(1).strip()
        # Don't use generic prompts as hostname
        if hostname.lower() not in ['firepower', '>', '#']:
            info['hostname'] = hostname
    
    # Model - multiple formats
    # 1. From ": Hardware:   FPR-1140, ..." in show tech
    model_match = re.search(r':\s*Hardware:\s*(FPR-\d+|Firepower\s*\d+)', version_output, re.IGNORECASE)
    if not model_match:
        # 2. "Model : Cisco Firepower 1140 Threat Defense..."
        model_match = re.search(r'[Mm]odel\s*:\s*(.+?)(?:[Vv]ersion|\(|\n|$)', version_output)
    if model_match:
        model = model_match.group(1).strip()
        model = re.sub(r'\s+', ' ', model).strip()
        info['model'] = model
    else:
        # 3. Extract from "Cisco Firepower 1140 Threat Defense v7.6.0"
        model_match = re.search(r'Cisco Firepower\s+(\d+)\s+Threat Defense', version_output)
        if model_match:
            info['model'] = f"Firepower {model_match.group(1)}"
    
    # Version - multiple formats
    # 1. "NGFW Version 7.6.0" format
    version_match = re.search(r'NGFW\s+Version\s+([\d\.]+)', version_output, re.IGNORECASE)
    if not version_match:
        # 2. "Threat Defense v7.6.0 (build 113)"
        version_match = re.search(r'Threat Defense\s+v?([\d\.]+)\s*(?:\(build\s*(\d+)\))?', version_output, re.IGNORECASE)
    if version_match:
        ver = version_match.group(1)
        build = version_match.group(2) if len(version_match.groups()) > 1 else None
        if build:
            info['firmware_version'] = f"{ver} (Build {build})"
        else:
            info['firmware_version'] = ver
    else:
        # 3. Fallback - any "Version X.X.X"
        version_match = re.search(r'[Vv]ersion\s+([\d\.]+)', version_output)
        if version_match:
            info['firmware_version'] = version_match.group(1)
    
    # Serial number - multiple formats
    serial_output = outputs.get('serial', '')
    # 1. From ": Serial Number: XXXXXXX" in show tech
    serial_match = re.search(r':\s*Serial\s*Number:\s*(\S+)', version_output, re.IGNORECASE)
    if not serial_match:
        # 2. From separate serial output
        serial_match = re.search(r'([A-Z0-9]{9,})', serial_output)
    if not serial_match:
        # 3. "Serial Number: XXX" format
        serial_match = re.search(r'[Ss]erial\s*[Nn]umber\s*[:\s]+(\S+)', version_output)
    if not serial_match:
        # 4. "SN: XXX" format
        serial_match = re.search(r'SN:\s*(\S+)', version_output)
    if serial_match:
        info['serial_number'] = serial_match.group(1)
    
    # Uptime - from show uptime or version output
    uptime_output = outputs.get('uptime', '')
    uptime_match = re.search(r'[Uu]ptime[:\s]+(.+)', uptime_output)
    if not uptime_match:
        uptime_match = re.search(r'[Uu]ptime[:\s]+(.+)', version_output)
    if not uptime_match:
        # Look for "up X days X hours" format
        uptime_match = re.search(r'[Uu]p\s+(\d+\s*days?,?\s*\d+\s*hours?)', uptime_output or version_output)
    if not uptime_match:
        uptime_match = re.search(r'[Uu]p\s+(\d+[dhms:\s]+)', uptime_output or version_output)
    if uptime_match:
        info['uptime'] = uptime_match.group(1).strip()
    
    # CPU - from show cpu
    cpu_output = outputs.get('cpu', '')
    # FTD might show "CPU utilization for 5 seconds = X%"
    cpu_match = re.search(r'(\d+(?:\.\d+)?)\s*%', cpu_output)
    if not cpu_match:
        cpu_match = re.search(r'CPU\s+[Uu]tilization.*?(\d+(?:\.\d+)?)', cpu_output)
    if cpu_match:
        info['cpu_usage'] = f"{cpu_match.group(1)}%"
    
    # Memory - from show memory
    memory_output = outputs.get('memory', '')
    
    # FTD show memory format (with variable whitespace):
    # Free memory:        2023768569 bytes (40%)
    # Used memory:        3090903144 bytes (60%)
    # Total memory:       5114671713 bytes (100%)
    total_match = re.search(r'Total\s+memory:\s*([\d,]+)\s*bytes\s*\((\d+)%\)', memory_output, re.IGNORECASE)
    used_match = re.search(r'Used\s+memory:\s*([\d,]+)\s*bytes\s*\((\d+)%\)', memory_output, re.IGNORECASE)
    free_match = re.search(r'Free\s+memory:\s*([\d,]+)\s*bytes\s*\((\d+)%\)', memory_output, re.IGNORECASE)
    
    if total_match:
        total_bytes = int(total_match.group(1).replace(',', ''))
        total_gb = round(total_bytes / (1024**3), 1)
        info['memory_total'] = f"{total_gb} GB"
    
    if used_match:
        used_bytes = int(used_match.group(1).replace(',', ''))
        used_gb = round(used_bytes / (1024**3), 1)
        used_percent = used_match.group(2)
        info['memory_used'] = f"{used_gb} GB"
        info['memory_percent'] = f"{used_percent}%"
    elif free_match and total_match:
        # Calculate used from total - free
        free_percent = int(free_match.group(2))
        used_percent = 100 - free_percent
        info['memory_percent'] = f"{used_percent}%"
    
    # FMC management status from show managers
    managers_output = outputs.get('managers', '')
    if managers_output:
        if 'Managed locally' in managers_output or 'No managers' in managers_output:
            pass  # Local management, no extra info needed
        elif 'FMC' in managers_output or 'CDO' in managers_output:
            fmc_match = re.search(r'(\d+\.\d+\.\d+\.\d+)', managers_output)
            if fmc_match:
                info['extra'] = f"Managed by FMC: {fmc_match.group(1)}"
    
    return info
