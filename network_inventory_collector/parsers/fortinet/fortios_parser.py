"""
Parser for Fortinet FortiOS devices.
"""

import re


def parse_fortinet(outputs: dict) -> dict:
    """Parse Fortinet FortiOS output"""
    info = {}
    
    status = outputs.get('version', '')
    
    # Hostname
    hostname_match = re.search(r'Hostname:\s*(\S+)', status)
    if hostname_match:
        info['hostname'] = hostname_match.group(1)
    
    # Model - FortiGate model from "Version: FortiGate-60F v7.0.15"
    model_match = re.search(r'Version:\s*(FortiGate-\S+)', status)
    if model_match:
        info['model'] = model_match.group(1)
    else:
        # Fallback: try to get model from Platform Type
        model_match = re.search(r'Platform Type:\s*(\S+)', status)
        if model_match:
            info['model'] = model_match.group(1)
    
    # Version - extract full version like "v7.0.15,build0632"
    version_match = re.search(r'(v[\d\.]+(?:,build\d+)?)', status)
    if version_match:
        info['firmware_version'] = version_match.group(1)
    
    # Serial
    serial_match = re.search(r'Serial-Number:\s*(\S+)', status)
    if serial_match:
        info['serial_number'] = serial_match.group(1)
    
    # Performance stats from 'get system performance status'
    perf = outputs.get('cpu', '')
    
    # CPU - format: "CPU states: 0% user 0% system 0% nice 100% idle ..."
    # Calculate CPU usage as 100% - idle%
    idle_match = re.search(r'CPU states:.*?(\d+)%\s*idle', perf)
    if idle_match:
        idle_pct = int(idle_match.group(1))
        cpu_usage = 100 - idle_pct
        info['cpu_usage'] = f"{cpu_usage}%"
    else:
        # Alternative format: "CPU: 5%"
        cpu_match = re.search(r'CPU:\s*(\d+)%', perf)
        if cpu_match:
            info['cpu_usage'] = f"{cpu_match.group(1)}%"
    
    # Memory - format: "Memory: 1963896k total, 1079132k used (54.9%), 610076k free (31.1%)"
    mem_match = re.search(r'Memory:\s*([\d]+)k\s*total,\s*([\d]+)k\s*used\s*\(([\d.]+)%\)', perf)
    if mem_match:
        total_kb = int(mem_match.group(1))
        used_kb = int(mem_match.group(2))
        used_pct = mem_match.group(3)
        
        # Convert to human readable
        total_mb = total_kb / 1024
        used_mb = used_kb / 1024
        
        if total_mb > 1024:
            info['memory_total'] = f"{total_mb/1024:.1f} GB"
        else:
            info['memory_total'] = f"{total_mb:.0f} MB"
            
        if used_mb > 1024:
            info['memory_used'] = f"{used_mb/1024:.1f} GB"
        else:
            info['memory_used'] = f"{used_mb:.0f} MB"
            
        info['memory_percent'] = f"{used_pct}%"
    else:
        # Alternative format: "Memory: 55%"
        mem_match = re.search(r'Memory:\s*(\d+)%', perf)
        if mem_match:
            info['memory_percent'] = f"{mem_match.group(1)}%"
    
    # Uptime from performance output
    uptime_match = re.search(r'Uptime:\s*(.+?)(?:\n|$)', perf)
    if uptime_match:
        info['uptime'] = uptime_match.group(1).strip()
    
    return info
