"""
Ubiquiti UniFi Access Point output parser.
UniFi APs run a Linux-based OS with proprietary commands.
"""

import re


def parse_ubiquiti_unifi_ap(outputs: dict) -> dict:
    """
    Parse Ubiquiti UniFi Access Point output (Linux-based).
    
    Expected commands:
        'version': info command output
        'inventory': cat /etc/board.info
        'cpu': ubnt-systool cpuload
        'memory': cat /proc/meminfo
    
    Args:
        outputs: Dictionary containing command outputs
        
    Returns:
        Dictionary with parsed device information including:
        - hostname: Device hostname
        - model: Device model (U6-Lite, UAP-AC-Pro, etc.)
        - firmware_version: Software version
        - serial_number: Serial number or MAC address
        - uptime: Formatted uptime
        - cpu_usage: CPU usage percentage
        - memory_total: Total memory
        - memory_used: Used memory
        - memory_percent: Memory usage percentage
    """
    info = {}
    
    # The 'info' command output
    info_output = outputs.get('version', '')
    
    # Hostname - from info command "Hostname: U6-Lite"
    hostname_match = re.search(r'Hostname:\s*(\S+)', info_output)
    if hostname_match:
        info['hostname'] = hostname_match.group(1)
    
    # Model - from info command "Model: U6-Lite" or "Model: UAP-AC-Pro"
    model_match = re.search(r'Model:\s*(\S+)', info_output)
    if model_match:
        info['model'] = model_match.group(1)
    
    # Version - from info command "Version: 5.60.23.13051"
    version_match = re.search(r'Version:\s*(\S+)', info_output)
    if version_match:
        info['firmware_version'] = version_match.group(1)
    
    # Serial number - from /etc/board.info "serialno=xxxxx"
    board_output = outputs.get('inventory', '')
    serial_match = re.search(r'serialno=(\S+)', board_output)
    if serial_match:
        info['serial_number'] = serial_match.group(1)
    else:
        # Alternative: MAC address is often used as serial for UniFi
        mac_match = re.search(r'MAC Address:\s*(\S+)', info_output)
        if mac_match:
            info['serial_number'] = mac_match.group(1).replace(':', '')
    
    # Uptime - from info command "Uptime: 430867 seconds"
    uptime_match = re.search(r'Uptime:\s*(\d+)\s*seconds?', info_output)
    if uptime_match:
        uptime_sec = int(uptime_match.group(1))
        days = uptime_sec // 86400
        hours = (uptime_sec % 86400) // 3600
        minutes = (uptime_sec % 3600) // 60
        info['uptime'] = f"{days}d {hours}h {minutes}m"
    
    # CPU from ubnt-systool cpuload
    cpu_output = outputs.get('cpu', '')
    # Output might be just a number or "XX%"
    cpu_match = re.search(r'(\d+)', cpu_output)
    if cpu_match:
        info['cpu_usage'] = f"{cpu_match.group(1)}%"
    
    # Memory from /proc/meminfo
    memory_output = outputs.get('memory', '')
    total_match = re.search(r'MemTotal:\s*(\d+)\s*kB', memory_output)
    free_match = re.search(r'MemFree:\s*(\d+)\s*kB', memory_output)
    available_match = re.search(r'MemAvailable:\s*(\d+)\s*kB', memory_output)
    
    if total_match:
        total = int(total_match.group(1))
        info['memory_total'] = f"{total:,} KB"
        
        # Use MemAvailable if present, otherwise MemFree
        if available_match:
            available = int(available_match.group(1))
            used = total - available
        elif free_match:
            free = int(free_match.group(1))
            used = total - free
        else:
            used = 0
        
        if total > 0:
            percent = round((used / total) * 100, 1)
            info['memory_used'] = f"{used:,} KB"
            info['memory_percent'] = f"{percent}%"
    
    return info
