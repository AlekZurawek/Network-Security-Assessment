"""
Parser for HP ProCurve / Aruba switches.
"""

import re


def parse_hp_procurve(outputs: dict) -> dict:
    """Parse HP ProCurve output"""
    info = {}
    
    system_output = outputs.get('inventory', '')
    version_output = outputs.get('version', '')
    
    # Hostname
    name_match = re.search(r'System Name\s*:\s*(\S+)', system_output)
    if name_match:
        info['hostname'] = name_match.group(1)
    
    # Model
    model_match = re.search(r'Product Model\s*:\s*(\S+)', version_output)
    if not model_match:
        model_match = re.search(r'(J\d+\S*)', version_output)
    if model_match:
        info['model'] = model_match.group(1)
    
    # Version
    version_match = re.search(r'Software revision\s*:\s*(\S+)', version_output)
    if version_match:
        info['firmware_version'] = version_match.group(1)
    
    # Serial
    serial_match = re.search(r'Serial Number\s*:\s*(\S+)', system_output)
    if serial_match:
        info['serial_number'] = serial_match.group(1)
    
    return info
