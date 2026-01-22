#!/usr/bin/env python3
"""
Network Topology Diagram Generator v2
=====================================
Reads show-tech output files from the network inventory collector,
parses CDP and LLDP neighbor information, and generates a PowerPoint
presentation showing physical network connections.

Now also supports Meraki API raw JSON output for switch port topology.
Automatically deduplicates connections seen from both ends.

FIXED: Lines now route AROUND device boxes instead of crossing through them.
FIXED: Connection labels are now larger and properly sized.

Usage:
    python network_topology_generator_v2.py [options]

Options:
    --input-dir DIR     Directory to scan (default: current directory)
    --output FILE       Output PowerPoint file (default: network_topology.pptx)
    --width INCHES      Slide width in inches (default: 56, max PowerPoint allows)
    --height INCHES     Slide height in inches (default: 40)
    --help              Show this help message

Requirements:
    pip install python-pptx networkx
"""

import os
import re
import sys
import json
import math
import argparse
import logging
from pathlib import Path
from dataclasses import dataclass, field
from typing import Dict, List, Set, Tuple, Optional, Any
from collections import defaultdict

# Third-party imports
try:
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
    from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
except ImportError:
    print("Missing required package: python-pptx")
    print("Install with: pip install python-pptx")
    sys.exit(1)

try:
    import networkx as nx
except ImportError:
    print("Missing required package: networkx")
    print("Install with: pip install networkx")
    sys.exit(1)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('topology_generator.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


# =============================================================================
# Data Classes
# =============================================================================

@dataclass
class Device:
    """Represents a network device"""
    hostname: str
    ip_address: str = ""
    device_type: str = "Unknown"
    vendor: str = "Unknown"
    model: str = ""
    
    @staticmethod
    def normalize_hostname(name: str) -> str:
        """Normalize hostname for comparison/lookup"""
        name = name.lower().strip()
        # Remove domain suffix
        if '.' in name and not name.replace('.', '').isdigit():
            name = name.split('.')[0]
        return name
    
    @staticmethod
    def is_mac_address(name: str) -> bool:
        """Check if hostname is just a MAC address"""
        name = name.lower().strip()
        # Format: aa:bb:cc:dd:ee:ff or aabbccddeeff or aa-bb-cc-dd-ee-ff
        if re.match(r'^([0-9a-f]{2}:){5}[0-9a-f]{2}$', name):
            return True
        if re.match(r'^([0-9a-f]{2}-){5}[0-9a-f]{2}$', name):
            return True
        if re.match(r'^[0-9a-f]{12}$', name):
            return True
        return False
    
    def __hash__(self):
        return hash(self.normalize_hostname(self.hostname))
    
    def __eq__(self, other):
        if isinstance(other, Device):
            return self.normalize_hostname(self.hostname) == self.normalize_hostname(other.hostname)
        return False
    
    def get_display_name(self) -> str:
        """Get a short display name for the device"""
        name = self.hostname
        if '.' in name:
            name = name.split('.')[0]
        return name[:30]


@dataclass
class Connection:
    """Represents a physical connection between devices"""
    local_device: str
    local_port: str
    remote_device: str
    remote_port: str
    protocol: str = "CDP"
    
    @staticmethod
    def _is_mac_address(name: str) -> bool:
        """Check if a name looks like a MAC address"""
        name = name.lower().strip()
        # Format: aa:bb:cc:dd:ee:ff or aabbccddeeff or aa-bb-cc-dd-ee-ff
        if re.match(r'^([0-9a-f]{2}:){5}[0-9a-f]{2}$', name):
            return True
        if re.match(r'^([0-9a-f]{2}-){5}[0-9a-f]{2}$', name):
            return True
        if re.match(r'^[0-9a-f]{12}$', name):
            return True
        return False
    
    @staticmethod
    def _normalize_device_name(name: str) -> str:
        """Normalize device name for comparison"""
        name = name.lower().strip()
        # Remove domain suffix
        if '.' in name and not name.replace('.', '').isdigit():
            name = name.split('.')[0]
        return name
    
    @staticmethod
    def _normalize_port_for_hash(port: str) -> str:
        """Normalize port name for hash comparison"""
        port = port.lower().strip()
        # Remove "port " prefix
        if port.startswith('port '):
            port = port[5:]
        # Common normalizations
        port = port.replace('gigabitethernet', 'gi')
        port = port.replace('tengigabitethernet', 'te')
        port = port.replace('fastethernet', 'fa')
        port = port.replace('ethernet', 'eth')
        # Remove leading zeros in slot/port numbers
        port = re.sub(r'/0+(\d)', r'/\1', port)
        return port
    
    def _get_normalized_endpoints(self) -> Tuple[Tuple[str, str], Tuple[str, str]]:
        """Get normalized and sorted endpoints for comparison"""
        local_dev = self._normalize_device_name(self.local_device)
        remote_dev = self._normalize_device_name(self.remote_device)
        local_port = self._normalize_port_for_hash(self.local_port)
        remote_port = self._normalize_port_for_hash(self.remote_port)
        
        # Sort so (A,B) and (B,A) produce same result
        endpoints = sorted([
            (local_dev, local_port),
            (remote_dev, remote_port)
        ])
        return (endpoints[0], endpoints[1])
    
    def has_mac_address_device(self) -> bool:
        """Check if either device in this connection is just a MAC address (no real hostname)"""
        return self._is_mac_address(self.local_device) or self._is_mac_address(self.remote_device)
    
    def __hash__(self):
        return hash(self._get_normalized_endpoints())
    
    def __eq__(self, other):
        if isinstance(other, Connection):
            return self._get_normalized_endpoints() == other._get_normalized_endpoints()
        return False


# =============================================================================
# STRICT CDP/LLDP Parser - Only parses real neighbor entries
# =============================================================================

class CDPLLDPParser:
    """
    Strictly parse CDP and LLDP neighbor information.
    Only matches the exact format of CDP/LLDP neighbor detail output.
    """
    
    @classmethod
    def parse_file(cls, filepath: Path) -> Tuple[Optional[Device], List[Connection]]:
        """Parse a show-tech file and extract device info and neighbor connections."""
        try:
            with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
        except Exception as e:
            logger.error(f"Could not read file {filepath}: {e}")
            return None, []
        
        # Extract device info from file header
        device = cls._parse_device_header(content, filepath)
        local_hostname = device.hostname if device else "Unknown"
        
        # Parse CDP neighbors - STRICT matching
        cdp_connections = cls._parse_cdp_detail_strict(content, local_hostname)
        
        # Parse LLDP neighbors - STRICT matching
        lldp_connections = cls._parse_lldp_detail_strict(content, local_hostname)
        
        # Deduplicate
        all_connections = list(set(cdp_connections + lldp_connections))
        
        logger.info(f"Parsed {filepath.name}: {len(cdp_connections)} CDP, {len(lldp_connections)} LLDP neighbors")
        
        return device, all_connections
    
    @classmethod
    def _parse_device_header(cls, content: str, filepath: Path) -> Optional[Device]:
        """Parse device information from show-tech header"""
        device = Device(hostname="Unknown")
        
        # Only look at first 2000 chars for header
        header = content[:2000]
        
        hostname_match = re.search(r'^Device:\s*(\S+)', header, re.MULTILINE)
        if hostname_match:
            device.hostname = hostname_match.group(1)
        
        ip_match = re.search(r'^IP Address:\s*(\d+\.\d+\.\d+\.\d+)', header, re.MULTILINE)
        if ip_match:
            device.ip_address = ip_match.group(1)
        
        category_match = re.search(r'^Category:\s*(.+)$', header, re.MULTILINE)
        if category_match:
            device.device_type = category_match.group(1).strip().replace('_', ' ')
        
        vendor_match = re.search(r'^Vendor:\s*(\S+)', header, re.MULTILINE)
        if vendor_match:
            device.vendor = vendor_match.group(1)
        
        model_match = re.search(r'^Model:\s*(.+)', header, re.MULTILINE)
        if model_match:
            device.model = model_match.group(1).strip()
        
        if device.hostname == "Unknown":
            filename = filepath.stem
            parts = filename.split('_show-tech_')
            if parts:
                device.hostname = parts[0]
        
        return device
    
    @classmethod
    def _parse_cdp_detail_strict(cls, content: str, local_hostname: str) -> List[Connection]:
        """
        STRICT CDP neighbor detail parser.
        
        Only matches entries in the exact format:
        -------------------------
        Device ID: <device_id>
        ...
        Interface: <local_intf>,  Port ID (outgoing port): <remote_port>
        """
        connections = []
        
        # Find all "show cdp neighbor detail" sections first
        # Section marker: "-- show cdp neighbor detail --"
        section_pattern = r'-{5,}\s*show cdp neighbor(?:s)? detail\s*-{5,}'
        
        for section_match in re.finditer(section_pattern, content, re.IGNORECASE):
            section_start = section_match.end()
            
            # Find end of this section - next "-- show" marker
            next_section = re.search(r'\n-{5,}\s*show\s+', content[section_start:], re.IGNORECASE)
            if next_section:
                section_end = section_start + next_section.start()
            else:
                section_end = min(section_start + 50000, len(content))
            
            section_content = content[section_start:section_end]
            
            # Now find individual CDP entries within this section
            # Each entry starts with a line of dashes followed by "Device ID:"
            # Split by the entry separator (line of 20+ dashes)
            entries = section_content.split('\n-------------------------')
            
            for entry in entries:
                # Must have Device ID
                device_match = re.search(r'Device ID:\s*(\S+)', entry)
                if not device_match:
                    continue
                
                remote_device = device_match.group(1).strip()
                
                # Must have Interface and Port ID on same line
                interface_match = re.search(
                    r'Interface:\s*(\S+),\s*Port ID \(outgoing port\):\s*(.+)',
                    entry
                )
                if not interface_match:
                    continue
                
                local_port = interface_match.group(1).strip()
                remote_port = interface_match.group(2).strip()
                
                conn = Connection(
                    local_device=local_hostname,
                    local_port=cls._normalize_port(local_port),
                    remote_device=remote_device,
                    remote_port=cls._normalize_port(remote_port),
                    protocol="CDP"
                )
                connections.append(conn)
        
        return connections
    
    @classmethod
    def _parse_lldp_detail_strict(cls, content: str, local_hostname: str) -> List[Connection]:
        """
        STRICT LLDP neighbor detail parser.
        
        Matches LLDP neighbor detail format with Local Intf, System Name/Chassis id, Port id.
        """
        connections = []
        
        # Pattern for LLDP neighbor detail entries
        # Typically: Local Intf: xxx ... System Name: xxx ... Port id: xxx
        pattern = re.compile(
            r'Local Intf:\s*(\S+)\s*\n'              # Local interface
            r'((?:.*?\n)*?)'                         # Lines in between
            r'(?:'
            r'System Name:\s*(\S+)'                  # System Name (preferred)
            r'|Chassis id:\s*(\S+)'                  # OR Chassis ID (fallback)
            r')\s*\n'
            r'((?:.*?\n)*?)'                         # More lines
            r'Port id:\s*(\S+)',                     # Port ID
            re.IGNORECASE
        )
        
        for match in pattern.finditer(content):
            local_intf = match.group(1).strip()
            system_name = match.group(3) or match.group(4)
            remote_port = match.group(6).strip() if match.group(6) else "Unknown"
            
            if not system_name:
                continue
            
            system_name = system_name.strip()
            
            # Skip MAC addresses (various formats)
            name_lower = system_name.lower()
            if re.match(r'^([0-9a-f]{2}:){5}[0-9a-f]{2}$', name_lower):
                continue
            if re.match(r'^([0-9a-f]{2}-){5}[0-9a-f]{2}$', name_lower):
                continue
            if re.match(r'^[0-9a-f]{12}$', name_lower):
                continue
            
            conn = Connection(
                local_device=local_hostname,
                local_port=cls._normalize_port(local_intf),
                remote_device=system_name,
                remote_port=cls._normalize_port(remote_port),
                protocol="LLDP"
            )
            connections.append(conn)
        
        return connections
    
    @staticmethod
    def _normalize_port(port: str) -> str:
        """Normalize port names for consistency"""
        port = port.strip()
        
        replacements = {
            'GigabitEthernet': 'Gi',
            'TenGigabitEthernet': 'Te',
            'FastEthernet': 'Fa',
            'Ethernet': 'Eth',
            'TwentyFiveGigE': '25G',
            'FortyGigabitEthernet': 'Fo',
            'HundredGigE': 'Hu',
            'Port-channel': 'Po',
            'port-channel': 'Po',
            'Management': 'Mgmt',
        }
        
        for full, abbrev in replacements.items():
            if port.startswith(full):
                port = port.replace(full, abbrev, 1)
                break
        
        return port


# =============================================================================
# Meraki API JSON Parser
# =============================================================================

class MerakiTopologyParser:
    """
    Parse Meraki API JSON output for topology information.
    Handles switch_ports_topology_discovery_byDevice JSON files.
    """
    
    @classmethod
    def parse_file(cls, filepath: Path) -> Tuple[List[Device], List[Connection]]:
        """Parse a Meraki JSON file and extract devices and connections."""
        devices = []
        connections = []
        
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except Exception as e:
            logger.error(f"Could not read Meraki JSON file {filepath}: {e}")
            return devices, connections
        
        # Handle switch_ports_topology_discovery_byDevice format
        items = data.get('items', [])
        if not items and isinstance(data, list):
            items = data
        
        for switch in items:
            # Create device entry for the switch
            hostname = switch.get('name', switch.get('serial', 'Unknown'))
            device = Device(
                hostname=hostname,
                device_type='Switch',
                vendor='Meraki',
                model=switch.get('model', ''),
            )
            devices.append(device)
            
            # Parse port connections
            ports = switch.get('ports', [])
            for port in ports:
                port_id = port.get('portId', '')
                
                # Parse CDP neighbors
                cdp_entries = port.get('cdp', [])
                remote_device_cdp = cls._extract_neighbor_name(cdp_entries)
                remote_port_cdp = cls._extract_neighbor_port(cdp_entries)
                
                if remote_device_cdp:
                    conn = Connection(
                        local_device=hostname,
                        local_port=f"Port {port_id}",
                        remote_device=remote_device_cdp,
                        remote_port=remote_port_cdp or "Unknown",
                        protocol="CDP"
                    )
                    connections.append(conn)
                
                # Parse LLDP neighbors
                lldp_entries = port.get('lldp', [])
                remote_device_lldp = cls._extract_neighbor_name(lldp_entries)
                remote_port_lldp = cls._extract_neighbor_port(lldp_entries)
                
                # Only add LLDP if different from CDP or CDP not present
                if remote_device_lldp and remote_device_lldp != remote_device_cdp:
                    conn = Connection(
                        local_device=hostname,
                        local_port=f"Port {port_id}",
                        remote_device=remote_device_lldp,
                        remote_port=remote_port_lldp or "Unknown",
                        protocol="LLDP"
                    )
                    connections.append(conn)
        
        logger.info(f"Parsed Meraki JSON {filepath.name}: {len(devices)} switches, {len(connections)} connections")
        return devices, connections
    
    @classmethod
    def _extract_neighbor_name(cls, tlv_entries: List[dict]) -> Optional[str]:
        """Extract neighbor device name from TLV entries"""
        # Priority order for device identification
        name_fields = ['System name', 'Device ID', 'System Name', 'system name']
        
        for field in name_fields:
            for entry in tlv_entries:
                if entry.get('name', '').lower() == field.lower():
                    value = entry.get('value', '').strip()
                    if value and not cls._is_mac_address(value):
                        # Clean up the name - remove domain suffix if present
                        if '.' in value and not value.replace('.', '').isdigit():
                            value = value.split('.')[0]
                        return value
        
        # Fallback to Chassis ID only if it's not a MAC address
        for entry in tlv_entries:
            if entry.get('name', '').lower() == 'chassis id':
                value = entry.get('value', '').strip()
                if value and not cls._is_mac_address(value):
                    return value
        
        return None
    
    @staticmethod
    def _is_mac_address(name: str) -> bool:
        """Check if a name looks like a MAC address"""
        name = name.lower().strip()
        # Format: aa:bb:cc:dd:ee:ff or aabbccddeeff or aa-bb-cc-dd-ee-ff
        if re.match(r'^([0-9a-f]{2}:){5}[0-9a-f]{2}$', name):
            return True
        if re.match(r'^([0-9a-f]{2}-){5}[0-9a-f]{2}$', name):
            return True
        if re.match(r'^[0-9a-f]{12}$', name):
            return True
        return False
    
    @classmethod
    def _extract_neighbor_port(cls, tlv_entries: List[dict]) -> Optional[str]:
        """Extract neighbor port from TLV entries"""
        port_fields = ['Port ID', 'Port Description', 'Port id', 'port id']
        
        for field in port_fields:
            for entry in tlv_entries:
                if entry.get('name', '').lower() == field.lower():
                    value = entry.get('value', '').strip()
                    if value:
                        return cls._normalize_port(value)
        return None
    
    @staticmethod
    def _normalize_port(port: str) -> str:
        """Normalize port names for consistency"""
        port = port.strip()
        
        replacements = {
            'GigabitEthernet': 'Gi',
            'TenGigabitEthernet': 'Te',
            'FastEthernet': 'Fa',
            'Ethernet': 'Eth',
            'Port-channel': 'Po',
        }
        
        for full, abbrev in replacements.items():
            if port.startswith(full):
                port = port.replace(full, abbrev, 1)
                break
        
        return port
    
    @classmethod
    def parse_devices_json(cls, filepath: Path) -> Tuple[List[Device], Dict[str, Device]]:
        """
        Parse Meraki devices.json to get device inventory and MAC lookup.
        
        Returns:
            Tuple of (devices list, mac_to_device dict)
        """
        devices = []
        mac_lookup = {}  # MAC (normalized) -> Device
        
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except Exception as e:
            logger.error(f"Could not read Meraki devices JSON {filepath}: {e}")
            return devices, mac_lookup
        
        if not isinstance(data, list):
            return devices, mac_lookup
        
        for dev in data:
            model = dev.get('model', '')
            device_type = cls._get_device_type(model)
            serial = dev.get('serial', '')
            mac = dev.get('mac', '')
            name = dev.get('name', '').strip()
            
            # If name is empty, create a name from model/serial
            if not name:
                if model:
                    name = f"{model}"
                    if serial:
                        name = f"{model}-{serial[-4:]}"  # Last 4 chars of serial
                elif serial:
                    name = serial
                else:
                    name = mac.replace(':', '') if mac else 'Unknown'
            
            device = Device(
                hostname=name,
                ip_address=dev.get('lanIp', dev.get('wan1Ip', '')),
                device_type=device_type,
                vendor='Meraki',
                model=model,
            )
            devices.append(device)
            
            # Add to MAC lookup (normalize MAC - remove colons, lowercase)
            if mac:
                mac_normalized = mac.replace(':', '').replace('-', '').lower()
                mac_lookup[mac_normalized] = device
        
        logger.info(f"Parsed Meraki devices JSON {filepath.name}: {len(devices)} devices, {len(mac_lookup)} MAC mappings")
        return devices, mac_lookup
    
    @staticmethod
    def _get_device_type(model: str) -> str:
        """Determine device type from Meraki model number"""
        model_upper = model.upper()
        if model_upper.startswith('MR') or model_upper.startswith('CW'):
            return 'Access Point'
        elif model_upper.startswith('MS'):
            return 'Switch'
        elif model_upper.startswith('MX') or model_upper.startswith('Z'):
            return 'Firewall'
        elif model_upper.startswith('MV'):
            return 'Camera'
        elif model_upper.startswith('MT'):
            return 'Sensor'
        elif model_upper.startswith('MG'):
            return 'Router'
        return 'Unknown'


# =============================================================================
# Topology Builder
# =============================================================================

class TopologyBuilder:
    """Build network topology from parsed data"""
    
    def __init__(self):
        self.devices: Dict[str, Device] = {}  # normalized hostname -> Device
        self.connections: Set[Connection] = set()
        self.graph = nx.Graph()
        self._name_aliases: Dict[str, str] = {}  # alias -> canonical name
        self._mac_lookup: Dict[str, Device] = {}  # MAC (no colons, lowercase) -> Device
    
    def set_mac_lookup(self, mac_lookup: Dict[str, Device]):
        """Set the MAC address to device lookup table"""
        self._mac_lookup = mac_lookup
        logger.info(f"MAC lookup table set with {len(mac_lookup)} entries")
    
    def _resolve_mac_to_device(self, mac_or_name: str) -> Optional[Device]:
        """Try to resolve a MAC address to a device using the lookup table"""
        # Normalize - remove colons/dashes, lowercase
        normalized = mac_or_name.replace(':', '').replace('-', '').lower()
        return self._mac_lookup.get(normalized)
    
    def _normalize_hostname(self, name: str) -> str:
        """Normalize hostname for consistent lookup"""
        # First check if this is a MAC address we can resolve
        if Device.is_mac_address(name):
            resolved = self._resolve_mac_to_device(name)
            if resolved:
                name = resolved.hostname
        
        norm = Device.normalize_hostname(name)
        # Check if this name has an alias
        return self._name_aliases.get(norm, norm)
    
    def _extract_name_from_meraki_cdp(self, cdp_name: str) -> Optional[str]:
        """
        Extract the actual device name from Meraki CDP format.
        Meraki CDP names look like: "Meraki MS350-24P - main switch"
        We want to extract: "main switch"
        """
        if ' - ' in cdp_name:
            parts = cdp_name.split(' - ', 1)
            if len(parts) == 2 and parts[0].lower().startswith('meraki'):
                return parts[1].strip()
        return None
    
    def _find_matching_device(self, name: str) -> Optional[str]:
        """
        Try to find an existing device that matches this name.
        Handles cases like:
        - "Meraki MS350-24P - main switch" matching "main switch"
        - "Meraki MS350-24P - m" matching "main switch" (truncated CDP name)
        """
        name_norm = Device.normalize_hostname(name)
        
        # Direct match
        if name_norm in self.devices:
            return name_norm
        
        # Check aliases
        if name_norm in self._name_aliases:
            return self._name_aliases[name_norm]
        
        # Try to extract name from Meraki CDP format: "Meraki MS350-24P - main switch"
        extracted = self._extract_name_from_meraki_cdp(name)
        if extracted:
            extracted_norm = Device.normalize_hostname(extracted)
            
            # Direct match on extracted name
            if extracted_norm in self.devices:
                self._name_aliases[name_norm] = extracted_norm
                return extracted_norm
            
            # Check if extracted name is alias
            if extracted_norm in self._name_aliases:
                canonical = self._name_aliases[extracted_norm]
                self._name_aliases[name_norm] = canonical
                return canonical
            
            # Partial matching - extracted might be truncated (e.g., "m" for "main switch")
            # Check if any existing device name STARTS WITH the extracted name
            for existing_norm in self.devices:
                existing_device = self.devices[existing_norm]
                existing_name = existing_device.hostname.lower()
                extracted_lower = extracted.lower()
                
                # Check if existing name starts with extracted (handles truncation)
                # "main switch" starts with "m" or "main"
                if len(extracted_lower) >= 1 and existing_name.startswith(extracted_lower):
                    self._name_aliases[name_norm] = existing_norm
                    logger.debug(f"Matched truncated name '{name}' to '{existing_device.hostname}'")
                    return existing_norm
                
                # Check if extracted name starts with existing (handles full vs short names)
                if len(existing_name) >= 2 and extracted_lower.startswith(existing_name):
                    self._name_aliases[name_norm] = existing_norm
                    return existing_norm
        
        # Try partial matching on the full name - but be careful about numeric suffixes
        for existing_norm in self.devices:
            existing_device = self.devices[existing_norm]
            existing_name = existing_device.hostname.lower()
            name_lower = name.lower()
            
            # Skip partial matching if names differ only by numeric suffix
            # e.g., "ap-1" should not match "ap-10"
            existing_base = re.sub(r'\d+$', '', existing_name)
            new_base = re.sub(r'\d+$', '', name_lower)
            if existing_base == new_base and existing_base != existing_name:
                # Same base with different numbers - don't match
                continue
            
            # Check if existing name is contained in the new name
            if existing_name in name_lower and len(existing_name) > 5:
                self._name_aliases[name_norm] = existing_norm
                return existing_norm
            
            # Check if new name is contained in existing name
            if name_norm in existing_name and len(name_norm) > 5:
                self._name_aliases[name_norm] = existing_norm
                return existing_norm
        
        return None
    
    def add_device(self, device: Device):
        """Add a device to the topology"""
        # Try to resolve MAC address to real device name
        if Device.is_mac_address(device.hostname):
            resolved = self._resolve_mac_to_device(device.hostname)
            if resolved:
                # Use the resolved device info but keep any extra info from current device
                device = Device(
                    hostname=resolved.hostname,
                    ip_address=device.ip_address or resolved.ip_address,
                    device_type=device.device_type if device.device_type != "Unknown" else resolved.device_type,
                    vendor=device.vendor if device.vendor != "Unknown" else resolved.vendor,
                    model=device.model or resolved.model,
                )
            else:
                logger.debug(f"Skipping unresolvable MAC-address device: {device.hostname}")
                return
        
        # Check if this device matches an existing one
        existing_key = self._find_matching_device(device.hostname)
        hostname_norm = existing_key if existing_key else Device.normalize_hostname(device.hostname)
        
        if hostname_norm in self.devices:
            existing = self.devices[hostname_norm]
            # Merge info - prefer non-empty/non-Unknown values
            if device.ip_address and not existing.ip_address:
                existing.ip_address = device.ip_address
            if device.device_type != "Unknown" and existing.device_type == "Unknown":
                existing.device_type = device.device_type
            if device.vendor != "Unknown" and existing.vendor == "Unknown":
                existing.vendor = device.vendor
            if device.model and not existing.model:
                existing.model = device.model
            # Prefer shorter/cleaner hostname (without "Meraki MS350-24P - " prefix)
            if len(device.hostname) < len(existing.hostname) and not device.hostname.lower().startswith('meraki'):
                existing.hostname = device.hostname
            elif existing.hostname.lower().startswith('meraki') and not device.hostname.lower().startswith('meraki'):
                existing.hostname = device.hostname
        else:
            self.devices[hostname_norm] = device
            self.graph.add_node(hostname_norm, device=device)
    
    def _create_device_from_name(self, name: str) -> Device:
        """
        Create a Device from a hostname, inferring device type from the name.
        Handles Meraki-style names like "Meraki MX67 - London-OAC-01"
        """
        device_type = "Unknown"
        model = ""
        name_lower = name.lower()
        
        # Check for Meraki-style names: "Meraki <MODEL> - <name>"
        if name_lower.startswith('meraki '):
            parts = name.split(' - ', 1)
            if len(parts) >= 1:
                # Extract model from "Meraki MX67" or "Meraki MS350-24P"
                model_part = parts[0].replace('Meraki ', '').replace('meraki ', '')
                model = model_part.split()[0] if model_part else ''
                
                # Determine type from model
                model_upper = model.upper()
                if model_upper.startswith('MX') or model_upper.startswith('Z'):
                    device_type = "Firewall"
                elif model_upper.startswith('MS'):
                    device_type = "Switch"
                elif model_upper.startswith('MR') or model_upper.startswith('CW'):
                    device_type = "Access Point"
                elif model_upper.startswith('MV'):
                    device_type = "Camera"
                elif model_upper.startswith('MT'):
                    device_type = "Sensor"
                elif model_upper.startswith('MG'):
                    device_type = "Router"
        
        # Check hostname patterns for non-Meraki devices
        elif any(x in name_lower for x in ['firewall', 'fw-', '-fw', 'asa', 'firepower', 'palo']):
            device_type = "Firewall"
        elif any(x in name_lower for x in ['router', 'rtr-', '-rtr', 'isr', 'asr']):
            device_type = "Router"
        elif any(x in name_lower for x in ['switch', 'sw-', '-sw']):
            device_type = "Switch"
        elif any(x in name_lower for x in ['wlc', 'wireless']):
            device_type = "WLC"
        elif any(x in name_lower for x in ['-ap', 'ap-', 'accesspoint']):
            device_type = "Access Point"
        elif any(x in name_lower for x in ['cam', 'camera', 'cctv']):
            device_type = "Camera"
        
        return Device(hostname=name, device_type=device_type, model=model, vendor="Meraki" if model else "Unknown")
    
    def add_connection(self, connection: Connection):
        """Add a connection to the topology (deduplicates automatically via set)"""
        # Try to resolve MAC addresses to device names first
        local_device = connection.local_device
        remote_device = connection.remote_device
        local_resolved_device = None
        remote_resolved_device = None
        
        if Connection._is_mac_address(local_device):
            local_resolved_device = self._resolve_mac_to_device(local_device)
            if local_resolved_device:
                local_device = local_resolved_device.hostname
                logger.debug(f"Resolved MAC {connection.local_device} to {local_device}")
        
        if Connection._is_mac_address(remote_device):
            remote_resolved_device = self._resolve_mac_to_device(remote_device)
            if remote_resolved_device:
                remote_device = remote_resolved_device.hostname
                logger.debug(f"Resolved MAC {connection.remote_device} to {remote_device}")
        
        # Create a new connection with resolved names if needed
        if local_device != connection.local_device or remote_device != connection.remote_device:
            connection = Connection(
                local_device=local_device,
                local_port=connection.local_port,
                remote_device=remote_device,
                remote_port=connection.remote_port,
                protocol=connection.protocol
            )
        
        # Now check if still has unresolved MAC addresses
        if connection.has_mac_address_device():
            logger.info(f"FILTERED (unresolved MAC): {connection.local_device}:{connection.local_port} <-> {connection.remote_device}:{connection.remote_port}")
            return
        
        # Check if this connection already exists (handles reverse direction)
        if connection in self.connections:
            return  # Already have this connection
        
        self.connections.add(connection)
        
        # Resolve device names (handles "Meraki MS350-24P - main switch" -> "main switch")
        local_match = self._find_matching_device(connection.local_device)
        remote_match = self._find_matching_device(connection.remote_device)
        
        local_norm = local_match if local_match else Device.normalize_hostname(connection.local_device)
        remote_norm = remote_match if remote_match else Device.normalize_hostname(connection.remote_device)
        
        # Ensure devices exist (with resolved info if available from MAC lookup)
        if local_norm not in self.devices:
            if local_resolved_device:
                self.devices[local_norm] = local_resolved_device
            else:
                self.devices[local_norm] = self._create_device_from_name(connection.local_device)
            self.graph.add_node(local_norm, device=self.devices[local_norm])
        
        if remote_norm not in self.devices:
            if remote_resolved_device:
                self.devices[remote_norm] = remote_resolved_device
            else:
                self.devices[remote_norm] = self._create_device_from_name(connection.remote_device)
            self.graph.add_node(remote_norm, device=self.devices[remote_norm])
        
        # Add or update edge
        if self.graph.has_edge(local_norm, remote_norm):
            existing_data = self.graph.edges[local_norm, remote_norm]
            connections = existing_data.get('connections', [])
            # Only add if not already tracked
            if connection not in connections:
                connections.append(connection)
            existing_data['connections'] = connections
        else:
            self.graph.add_edge(local_norm, remote_norm, connections=[connection])
    
    def get_layout(self, width: float, height: float, margin: float = 2.0, **kwargs) -> Dict[str, Tuple[float, float]]:
        """
        Calculate positions for all devices using a hierarchical layout.
        
        FIXED: Uses much more spacing between devices to allow lines to pass through
        without crossing other devices.
        
        Hierarchy (top to bottom):
        - Tier 0 (top): Firewalls, MX appliances
        - Tier 1: Routers, WAN switches
        - Tier 2: Core/Distribution switches, WLC
        - Tier 3: Access switches
        - Tier 4 (bottom): Access points, cameras, sensors, end devices
        """
        if not self.graph.nodes():
            return {}
        
        # Define device type hierarchy (lower number = higher on diagram)
        def get_tier(hostname: str) -> int:
            device = self.devices.get(hostname)
            dtype = device.device_type.lower() if device else ''
            hostname_lower = hostname.lower()
            model = device.model.lower() if device and device.model else ''
            
            # Tier 0: Firewalls (top of network)
            if 'firewall' in dtype:
                return 0
            if 'mx' in hostname_lower or 'mx' in model:
                return 0
            if 'firepower' in hostname_lower or 'asa' in hostname_lower:
                return 0
            
            # Tier 1: Routers
            if 'router' in dtype:
                return 1
            
            # Tier 2: WLC and WAN/Core switches
            if 'wlc' in dtype or 'wireless' in dtype:
                return 2
            if 'switch' in dtype:
                if any(x in hostname_lower for x in ['wan', 'core', 'dist', 'main']):
                    return 2
                return 3
            
            # Tier 4: End devices (bottom)
            if any(x in dtype for x in ['access point', 'camera', 'sensor']):
                return 4
            if 'unknown' in dtype:
                if any(x in hostname_lower for x in ['ap-', '-ap', 'cw9', 'mr', 'air']):
                    return 4
                if any(x in hostname_lower for x in ['cam', 'mv', 'camera']):
                    return 4
                if any(x in hostname_lower for x in ['-pc', 'pc-', 'laptop', 'desktop', 'phone']):
                    return 4
                if hostname_lower.endswith('pc') or hostname_lower.endswith('-pc'):
                    return 4
            
            return 3  # Default to access layer
        
        # Group devices by tier
        tiers: Dict[int, List[str]] = {0: [], 1: [], 2: [], 3: [], 4: []}
        for hostname in self.graph.nodes():
            tier = get_tier(hostname)
            tiers[tier].append(hostname)
        
        # Remove empty tiers and renumber
        active_tiers = [(t, nodes) for t, nodes in sorted(tiers.items()) if nodes]
        num_tiers = len(active_tiers)
        
        if num_tiers == 0:
            return {}
        
        # Get device dimensions from kwargs
        device_box_width = kwargs.get('device_width', 5.0)
        device_box_height = kwargs.get('device_height', 2.5)
        
        # CRITICAL FIX: Use MUCH larger gaps to allow lines to pass between devices
        # Minimum 3" horizontal gap (was 1-2"), minimum 4" vertical gap
        horizontal_gap = max(5.0, kwargs.get('horizontal_gap', 5.0))
        vertical_gap = max(6.0, kwargs.get('vertical_gap', 6.0))
        
        # Reserve space for legend on right side
        legend_reserved = 9
        effective_width = width - 2 * margin - legend_reserved
        effective_height = height - 2 * margin - 6  # Space for title
        
        # Calculate spacing
        device_spacing = device_box_width + horizontal_gap
        row_height = device_box_height + vertical_gap
        
        # Find max devices in any tier to determine if we need multiple rows per tier
        max_in_tier = max(len(nodes) for _, nodes in active_tiers)
        
        # Calculate how many devices fit per row
        usable_width = effective_width - 4  # Extra margin
        max_per_row = max(1, int(usable_width / device_spacing))
        
        # Calculate total rows needed
        total_rows = 0
        tier_rows = {}
        for tier_idx, (tier_num, nodes) in enumerate(active_tiers):
            rows_needed = max(1, (len(nodes) + max_per_row - 1) // max_per_row)
            tier_rows[tier_idx] = rows_needed
            total_rows += rows_needed
        
        # Calculate vertical spacing
        available_height = effective_height - 4
        if total_rows > 1:
            actual_row_height = min(row_height, available_height / total_rows)
        else:
            actual_row_height = row_height
        
        scaled_pos = {}
        current_row = 0
        
        # Position devices
        for tier_idx, (tier_num, nodes) in enumerate(active_tiers):
            num_nodes = len(nodes)
            rows_in_tier = tier_rows[tier_idx]
            
            # Sort by degree (most connected first, placed in center)
            nodes_by_degree = sorted(nodes, key=lambda n: self.graph.degree(n), reverse=True)
            
            nodes_per_row = (num_nodes + rows_in_tier - 1) // rows_in_tier
            
            for row_in_tier in range(rows_in_tier):
                start_idx = row_in_tier * nodes_per_row
                end_idx = min(start_idx + nodes_per_row, num_nodes)
                row_nodes = nodes_by_degree[start_idx:end_idx]
                
                if not row_nodes:
                    continue
                
                y_base = margin + 5 + current_row * actual_row_height
                current_row += 1
                
                num_in_row = len(row_nodes)
                
                # Calculate horizontal positions with even spacing
                if num_in_row > 1:
                    total_width = (num_in_row - 1) * device_spacing
                    x_start = margin + (effective_width - total_width) / 2
                else:
                    x_start = margin + effective_width / 2 - device_box_width / 2
                
                # Position from center outward (highest degree in middle)
                positions_in_row = []
                center_idx = (num_in_row - 1) / 2
                
                for i in range(num_in_row):
                    if num_in_row > 1:
                        x_pos = x_start + i * device_spacing
                    else:
                        x_pos = x_start
                    positions_in_row.append(x_pos)
                
                # Assign positions - center high-degree nodes
                sorted_positions = sorted(positions_in_row)
                for i, node in enumerate(row_nodes):
                    # Alternate from center: 0->center, 1->left, 2->right, etc.
                    if i == 0:
                        pos_idx = len(sorted_positions) // 2
                    elif i % 2 == 1:
                        pos_idx = len(sorted_positions) // 2 - (i + 1) // 2
                    else:
                        pos_idx = len(sorted_positions) // 2 + i // 2
                    
                    pos_idx = max(0, min(pos_idx, len(sorted_positions) - 1))
                    x_pos = sorted_positions[pos_idx]
                    sorted_positions.pop(pos_idx)
                    
                    scaled_pos[node] = (x_pos, y_base)
        
        # Second pass: optimize based on parent positions to reduce line crossings
        for _ in range(3):  # Iterate a few times
            for tier_idx, (tier_num, nodes) in enumerate(active_tiers):
                if len(nodes) <= 1:
                    continue
                
                # Group by row
                rows = {}
                for node in nodes:
                    y = scaled_pos[node][1]
                    y_key = round(y, 1)
                    if y_key not in rows:
                        rows[y_key] = []
                    rows[y_key].append(node)
                
                for y_key, row_nodes in rows.items():
                    if len(row_nodes) <= 1:
                        continue
                    
                    # Calculate ideal X based on connected nodes in OTHER tiers
                    ideal_positions = []
                    for node in row_nodes:
                        neighbor_xs = []
                        for neighbor in self.graph.neighbors(node):
                            if neighbor in scaled_pos and neighbor not in row_nodes:
                                neighbor_xs.append(scaled_pos[neighbor][0])
                        
                        if neighbor_xs:
                            ideal_x = sum(neighbor_xs) / len(neighbor_xs)
                        else:
                            ideal_x = scaled_pos[node][0]
                        
                        ideal_positions.append((node, ideal_x))
                    
                    # Sort by ideal position
                    ideal_positions.sort(key=lambda x: x[1])
                    
                    # Recalculate spacing
                    num_in_row = len(row_nodes)
                    total_width = (num_in_row - 1) * device_spacing
                    avg_ideal = sum(p[1] for p in ideal_positions) / num_in_row
                    x_start = avg_ideal - total_width / 2
                    x_start = max(margin, min(x_start, margin + effective_width - total_width))
                    
                    # Assign new X positions
                    for i, (node, _) in enumerate(ideal_positions):
                        new_x = x_start + i * device_spacing
                        old_y = scaled_pos[node][1]
                        scaled_pos[node] = (new_x, old_y)
        
        return scaled_pos
    
    def _edges_cross(self, p1, p2, p3, p4):
        """Check if line segment p1-p2 crosses p3-p4"""
        def ccw(A, B, C):
            return (C[1]-A[1]) * (B[0]-A[0]) > (B[1]-A[1]) * (C[0]-A[0])
        
        return ccw(p1,p3,p4) != ccw(p2,p3,p4) and ccw(p1,p2,p3) != ccw(p1,p2,p4)
    
    def get_statistics(self) -> Dict[str, Any]:
        """Get topology statistics"""
        stats = {
            'total_devices': len(self.devices),
            'total_connections': len(self.connections),
            'device_types': defaultdict(int),
            'connection_types': {'CDP': 0, 'LLDP': 0},
        }
        
        for device in self.devices.values():
            stats['device_types'][device.device_type] += 1
        
        for conn in self.connections:
            stats['connection_types'][conn.protocol] += 1
        
        return stats


# =============================================================================
# Line Routing - Avoid Device Boxes (BULLETPROOF VERSION)
# =============================================================================

class LineRouter:
    """
    Routes lines between devices, avoiding collisions with other device boxes.
    Uses point-sampling for BULLETPROOF collision detection.
    """
    
    def __init__(self, positions: Dict[str, Tuple[float, float]], 
                 device_width: float, device_height: float,
                 padding: float = 0.5):
        self.positions = positions
        self.device_width = device_width
        self.device_height = device_height
        self.padding = padding
        
        # Build list of device bounding boxes (with padding)
        # Format: (hostname, left, top, right, bottom)
        self.boxes = {}  # hostname -> (left, top, right, bottom)
        for hostname, (x, y) in positions.items():
            self.boxes[hostname] = (
                x - padding,                    # left
                y - padding,                    # top
                x + device_width + padding,     # right
                y + device_height + padding     # bottom
            )
    
    def get_device_center(self, hostname: str) -> Tuple[float, float]:
        """Get center point of a device"""
        x, y = self.positions[hostname]
        return (x + self.device_width / 2, y + self.device_height / 2)
    
    def get_connection_point(self, from_host: str, to_host: str) -> Tuple[float, float]:
        """Get connection point on edge of from_host facing to_host."""
        x1, y1 = self.positions[from_host]
        x2, y2 = self.positions[to_host]
        
        cx1 = x1 + self.device_width / 2
        cy1 = y1 + self.device_height / 2
        cx2 = x2 + self.device_width / 2
        cy2 = y2 + self.device_height / 2
        
        dx = cx2 - cx1
        dy = cy2 - cy1
        
        if abs(dx) > abs(dy):
            if dx > 0:
                return (x1 + self.device_width, cy1)
            else:
                return (x1, cy1)
        else:
            if dy > 0:
                return (cx1, y1 + self.device_height)
            else:
                return (cx1, y1)
    
    def _point_in_box(self, px: float, py: float, left: float, top: float, 
                      right: float, bottom: float) -> bool:
        """Check if point (px, py) is inside the box"""
        return left < px < right and top < py < bottom
    
    def _line_hits_box(self, x1: float, y1: float, x2: float, y2: float,
                       left: float, top: float, right: float, bottom: float) -> bool:
        """
        BULLETPROOF check if line segment hits a box.
        Uses point sampling along the line - simple and reliable.
        """
        # Sample 50 points along the line
        num_samples = 50
        for i in range(num_samples + 1):
            t = i / num_samples
            px = x1 + t * (x2 - x1)
            py = y1 + t * (y2 - y1)
            
            if self._point_in_box(px, py, left, top, right, bottom):
                return True
        
        return False
    
    def find_blocking_devices(self, x1: float, y1: float, x2: float, y2: float,
                              exclude_hosts: Set[str]) -> List[str]:
        """Find all devices that a line segment would pass through."""
        blocking = []
        for hostname, (left, top, right, bottom) in self.boxes.items():
            if hostname in exclude_hosts:
                continue
            if self._line_hits_box(x1, y1, x2, y2, left, top, right, bottom):
                blocking.append(hostname)
        return blocking
    
    def route_line(self, from_host: str, to_host: str) -> List[Tuple[float, float]]:
        """
        Calculate a path from from_host to to_host that avoids all other devices.
        """
        start = self.get_connection_point(from_host, to_host)
        end = self.get_connection_point(to_host, from_host)
        
        exclude = {from_host, to_host}
        
        # Check if direct line is clear
        blocking = self.find_blocking_devices(start[0], start[1], end[0], end[1], exclude)
        
        if not blocking:
            return [start, end]
        
        # Need to route around obstacles
        print(f"  Routing: {from_host} -> {to_host} (blocked by {len(blocking)} devices)")
        return self._route_around(start, end, blocking, exclude)
    
    def _route_around(self, start: Tuple[float, float], end: Tuple[float, float],
                      blocking: List[str], exclude: Set[str]) -> List[Tuple[float, float]]:
        """Route around blocking devices - simplified version relying on better spacing."""
        start_x, start_y = start
        end_x, end_y = end
        
        # Get bounding box of blocking devices
        all_left = min(self.boxes[h][0] for h in blocking)
        all_right = max(self.boxes[h][2] for h in blocking)
        
        # Try simple L-routes with increasing margins
        for margin in [1.5, 3.0, 5.0, 8.0, 12.0]:
            # Try going LEFT around
            route_x = all_left - margin
            path = [start, (route_x, start_y), (route_x, end_y), end]
            if self._path_clear(path, exclude):
                print(f"    -> Routed LEFT (margin {margin})")
                return path
            
            # Try going RIGHT around
            route_x = all_right + margin
            path = [start, (route_x, start_y), (route_x, end_y), end]
            if self._path_clear(path, exclude):
                print(f"    -> Routed RIGHT (margin {margin})")
                return path
        
        print(f"    ❌ Could not find clear route!")
        return [start, end]
    
    def _path_clear(self, path: List[Tuple[float, float]], exclude: Set[str]) -> bool:
        """Check if entire path is clear of obstacles."""
        for i in range(len(path) - 1):
            x1, y1 = path[i]
            x2, y2 = path[i + 1]
            if self.find_blocking_devices(x1, y1, x2, y2, exclude):
                return False
        return True
    
    def get_path_midpoint(self, path: List[Tuple[float, float]]) -> Tuple[float, float]:
        """Get midpoint of path for label placement."""
        if len(path) == 2:
            return ((path[0][0] + path[1][0]) / 2, (path[0][1] + path[1][1]) / 2)
        
        # Find point at half total length
        total_length = 0
        segment_lengths = []
        
        for i in range(len(path) - 1):
            dx = path[i+1][0] - path[i][0]
            dy = path[i+1][1] - path[i][1]
            length = math.sqrt(dx*dx + dy*dy)
            segment_lengths.append(length)
            total_length += length
        
        target = total_length / 2
        current = 0
        
        for i, length in enumerate(segment_lengths):
            if current + length >= target:
                ratio = (target - current) / length if length > 0 else 0
                x = path[i][0] + ratio * (path[i+1][0] - path[i][0])
                y = path[i][1] + ratio * (path[i+1][1] - path[i][1])
                return (x, y)
            current += length
        
        return ((path[-2][0] + path[-1][0]) / 2, (path[-2][1] + path[-1][1]) / 2)


# =============================================================================
# PowerPoint Generator
# =============================================================================

class TopologyPowerPointGenerator:
    """Generate PowerPoint presentation with network topology diagram"""
    
    DEVICE_COLORS = {
        'Router': RGBColor(0x2E, 0x7D, 0x32),
        'Switch': RGBColor(0x15, 0x65, 0xC0),
        'Access Point': RGBColor(0x7B, 0x1F, 0xA2),
        'WLC': RGBColor(0xF5, 0x7C, 0x00),
        'Firewall': RGBColor(0xC6, 0x28, 0x28),
        'Camera': RGBColor(0x00, 0x97, 0xA7),
        'Sensor': RGBColor(0x68, 0x9F, 0x38),
        'Unknown': RGBColor(0x61, 0x61, 0x61),
        'Uncategorized': RGBColor(0x45, 0x45, 0x45),
    }
    
    # Layout constants - INCREASED spacing to prevent line crossings
    DEVICE_WIDTH = 5.0
    DEVICE_HEIGHT = 2.5
    HORIZONTAL_GAP = 5.0   # Increased from 4.0 - space for lines between devices
    VERTICAL_GAP = 6.0     # Increased from 4.0 - space for lines between rows
    MARGIN = 3.0
    LEGEND_WIDTH = 8.0
    PPTX_MAX = 56  # PowerPoint maximum dimension
    
    def __init__(self):
        # Slide size will be calculated in generate() based on topology
        self.prs = None
        self.width = None
        self.height = None
        # Dynamic sizing - may be reduced for large topologies
        self.device_width = self.DEVICE_WIDTH
        self.device_height = self.DEVICE_HEIGHT
        self.horizontal_gap = self.HORIZONTAL_GAP
        self.vertical_gap = self.VERTICAL_GAP
    
    def _calculate_slide_size(self, topology: 'TopologyBuilder') -> Tuple[float, float]:
        """Calculate slide size and adjust device/spacing sizes to fit within PowerPoint limits"""
        
        # Count devices per tier
        tier_counts = {0: 0, 1: 0, 2: 0, 3: 0, 4: 0}
        
        for hostname in topology.graph.nodes():
            device = topology.devices.get(hostname)
            dtype = device.device_type.lower() if device else ''
            hostname_lower = hostname.lower()
            model = device.model.lower() if device and device.model else ''
            
            if 'firewall' in dtype or 'mx' in hostname_lower or 'mx' in model or 'firepower' in hostname_lower:
                tier = 0
            elif 'router' in dtype:
                tier = 1
            elif 'wlc' in dtype or 'wireless' in dtype:
                tier = 2
            elif 'switch' in dtype:
                if any(x in hostname_lower for x in ['wan', 'core', 'dist', 'main']):
                    tier = 2
                else:
                    tier = 3
            elif any(x in dtype for x in ['access point', 'camera', 'sensor']):
                tier = 4
            else:
                tier = 3
            
            tier_counts[tier] += 1
        
        max_devices_in_tier = max(tier_counts.values()) if tier_counts else 1
        total_devices = sum(tier_counts.values())
        
        # Start with ideal values - using LARGER gaps for line clearance
        self.device_width = 5.0
        self.device_height = 2.5
        self.horizontal_gap = 5.0  # Enough space for lines to pass
        self.vertical_gap = 6.0    # Enough space for lines to pass
        
        # Calculate how many devices per row (aim for ~8-10 max for readability)
        devices_per_row = min(10, max(1, max_devices_in_tier))
        
        # Calculate rows needed
        total_rows = sum(
            (count + devices_per_row - 1) // devices_per_row 
            for count in tier_counts.values() if count > 0
        )
        
        # Calculate ideal dimensions
        device_spacing = self.device_width + self.horizontal_gap
        row_height = self.device_height + self.vertical_gap
        
        ideal_width = (devices_per_row * device_spacing) + self.LEGEND_WIDTH + (self.MARGIN * 2)
        ideal_height = (total_rows * row_height) + (self.MARGIN * 2) + 4
        
        # If it fits, use ideal
        if ideal_width <= self.PPTX_MAX and ideal_height <= self.PPTX_MAX:
            width = max(40, ideal_width)
            height = max(25, ideal_height)
        else:
            # Need to shrink - calculate scale factor
            width_scale = self.PPTX_MAX / ideal_width if ideal_width > self.PPTX_MAX else 1.0
            height_scale = self.PPTX_MAX / ideal_height if ideal_height > self.PPTX_MAX else 1.0
            scale = min(width_scale, height_scale)
            
            # Apply scale to device sizes and gaps (minimum sizes for readability)
            self.device_width = max(2.0, self.DEVICE_WIDTH * scale)
            self.device_height = max(1.0, self.DEVICE_HEIGHT * scale)
            self.horizontal_gap = max(1.0, self.HORIZONTAL_GAP * scale)
            self.vertical_gap = max(1.0, self.VERTICAL_GAP * scale)
            
            # Recalculate with new sizes
            device_spacing = self.device_width + self.horizontal_gap
            row_height = self.device_height + self.vertical_gap
            
            width = min(self.PPTX_MAX, (devices_per_row * device_spacing) + self.LEGEND_WIDTH + (self.MARGIN * 2))
            height = min(self.PPTX_MAX, (total_rows * row_height) + (self.MARGIN * 2) + 4)
            
            logger.info(f"Scaled down for {total_devices} devices: device={self.device_width:.1f}\"x{self.device_height:.1f}\", gaps={self.horizontal_gap:.1f}\"/{ self.vertical_gap:.1f}\"")
        
        width = max(40, min(width, self.PPTX_MAX))
        height = max(25, min(height, self.PPTX_MAX))
        
        logger.info(f"Slide size: {width:.0f}\" x {height:.0f}\" for {total_devices} devices ({total_rows} rows)")
        
        return width, height
    
    def generate(self, topology: TopologyBuilder, output_path: str):
        """Generate PowerPoint presentation with topology diagram."""
        
        # Auto-calculate slide size based on topology (also sets dynamic sizes)
        self.width, self.height = self._calculate_slide_size(topology)
        
        # Create presentation with calculated size
        self.prs = Presentation()
        self.prs.slide_width = Inches(self.width)
        self.prs.slide_height = Inches(self.height)
        
        # Calculate layout with dynamic dimensions
        positions = topology.get_layout(
            self.width, self.height, 
            margin=self.MARGIN,
            device_width=self.device_width,
            device_height=self.device_height,
            horizontal_gap=self.horizontal_gap,
            vertical_gap=self.vertical_gap
        )
        
        if not positions:
            logger.warning("No devices to display in topology")
            return
        
        blank_layout = self.prs.slide_layouts[6]
        slide = self.prs.slides.add_slide(blank_layout)
        
        self._add_title(slide, topology)
        
        # Create line router for obstacle avoidance
        # Use larger padding to ensure lines don't get too close to devices
        line_router = LineRouter(
            positions, 
            self.device_width, 
            self.device_height,
            padding=0.5  # Half inch padding around each device
        )
        
        # DEBUG: Print device count per tier
        print(f"\nLayout: {len(positions)} devices positioned")
        
        # Draw devices FIRST and store shape references (needed for connector attachment)
        device_shapes = self._draw_devices(slide, topology, positions)
        
        # Draw connections with routing around devices
        self._draw_connections_routed(slide, topology, positions, device_shapes, line_router)
        
        # Add legend
        self._add_legend(slide, topology)
        
        # Bring device shapes to FRONT LAST (on top of everything including legend)
        self._bring_shapes_to_front(slide, device_shapes.values())
        
        # VALIDATION: Check for rule violations and print debug info
        self._validate_diagram(topology, positions, line_router)
        
        self.prs.save(output_path)
        logger.info(f"Topology diagram saved to {output_path}")
    
    def _validate_diagram(self, topology: TopologyBuilder, 
                          positions: Dict[str, Tuple[float, float]],
                          line_router: LineRouter):
        """
        Validate the diagram and print warnings for any rule violations:
        1. Lines crossing other lines
        2. Objects overlapping other objects
        3. Lines crossing through objects
        """
        print("\n" + "="*60)
        print("DIAGRAM VALIDATION")
        print("="*60)
        
        violations_found = False
        
        # Collect all drawn paths
        drawn_paths = {}  # (from, to) -> path
        drawn_edges = set()
        
        for local, remote, data in topology.graph.edges(data=True):
            if (remote, local) in drawn_edges:
                continue
            drawn_edges.add((local, remote))
            
            if local not in positions or remote not in positions:
                continue
            
            path = line_router.route_line(local, remote)
            drawn_paths[(local, remote)] = path
        
        # Check 1: Lines crossing through objects
        print("\n[CHECK 1] Lines crossing through objects...")
        for (from_host, to_host), path in drawn_paths.items():
            exclude = {from_host, to_host}
            
            for i in range(len(path) - 1):
                x1, y1 = path[i]
                x2, y2 = path[i + 1]
                
                # Check against ALL devices
                for hostname, (left, top, right, bottom) in line_router.boxes.items():
                    if hostname in exclude:
                        continue
                    
                    # Sample points along the line
                    for t in range(51):
                        ratio = t / 50
                        px = x1 + ratio * (x2 - x1)
                        py = y1 + ratio * (y2 - y1)
                        
                        if left < px < right and top < py < bottom:
                            print(f"  ❌ VIOLATION: Line {from_host} -> {to_host} crosses through {hostname}")
                            print(f"     Segment: ({x1:.1f}, {y1:.1f}) -> ({x2:.1f}, {y2:.1f})")
                            print(f"     Point ({px:.1f}, {py:.1f}) is inside box ({left:.1f}, {top:.1f}, {right:.1f}, {bottom:.1f})")
                            violations_found = True
                            break
        
        if not violations_found:
            print("  ✓ No lines crossing through objects")
        
        # Check 2: Objects overlapping other objects
        print("\n[CHECK 2] Objects overlapping other objects...")
        overlap_found = False
        hostnames = list(positions.keys())
        for i, h1 in enumerate(hostnames):
            for h2 in hostnames[i+1:]:
                x1, y1 = positions[h1]
                x2, y2 = positions[h2]
                
                # Check if boxes overlap
                left1, top1 = x1, y1
                right1, bottom1 = x1 + self.device_width, y1 + self.device_height
                left2, top2 = x2, y2
                right2, bottom2 = x2 + self.device_width, y2 + self.device_height
                
                if not (right1 < left2 or right2 < left1 or bottom1 < top2 or bottom2 < top1):
                    print(f"  ❌ VIOLATION: {h1} overlaps {h2}")
                    overlap_found = True
                    violations_found = True
        
        if not overlap_found:
            print("  ✓ No objects overlapping")
        
        # Check 3: Lines crossing other lines
        print("\n[CHECK 3] Lines crossing other lines...")
        crossing_found = False
        path_items = list(drawn_paths.items())
        
        for i, ((from1, to1), path1) in enumerate(path_items):
            for (from2, to2), path2 in path_items[i+1:]:
                # Check each segment of path1 against each segment of path2
                for seg1_idx in range(len(path1) - 1):
                    for seg2_idx in range(len(path2) - 1):
                        if self._segments_cross(
                            path1[seg1_idx], path1[seg1_idx + 1],
                            path2[seg2_idx], path2[seg2_idx + 1]
                        ):
                            print(f"  ⚠ WARNING: Line {from1}->{to1} crosses line {from2}->{to2}")
                            crossing_found = True
        
        if not crossing_found:
            print("  ✓ No lines crossing other lines")
        
        # Summary
        print("\n" + "-"*60)
        if violations_found:
            print("❌ VALIDATION FAILED - See violations above")
        else:
            print("✓ ALL VALIDATIONS PASSED")
        print("-"*60 + "\n")
    
    def _segments_cross(self, p1: Tuple[float, float], p2: Tuple[float, float],
                        p3: Tuple[float, float], p4: Tuple[float, float]) -> bool:
        """Check if line segment p1-p2 crosses p3-p4 (excluding endpoints)"""
        def ccw(A, B, C):
            return (C[1] - A[1]) * (B[0] - A[0]) > (B[1] - A[1]) * (C[0] - A[0])
        
        # Check if segments intersect
        if ccw(p1, p3, p4) != ccw(p2, p3, p4) and ccw(p1, p2, p3) != ccw(p1, p2, p4):
            # They intersect - but exclude if they share an endpoint
            eps = 0.01
            for pa in [p1, p2]:
                for pb in [p3, p4]:
                    if abs(pa[0] - pb[0]) < eps and abs(pa[1] - pb[1]) < eps:
                        return False  # Shared endpoint, not a crossing
            return True
        return False
    
    def _bring_shapes_to_front(self, slide, shapes):
        """
        Bring shapes to the front (top of z-order) by moving their XML elements
        to the end of the shape tree.
        """
        spTree = slide.shapes._spTree
        
        for shape in shapes:
            try:
                shape_elm = shape._element
                parent = shape_elm.getparent()
                if parent is not None:
                    # Remove and re-append to move to end (top of z-order)
                    parent.remove(shape_elm)
                    parent.append(shape_elm)
            except Exception as e:
                logger.debug(f"Could not bring shape to front: {e}")
    
    def _add_title(self, slide, topology: TopologyBuilder):
        """Add title to the slide"""
        stats = topology.get_statistics()
        
        left = Inches(1)
        top = Inches(0.5)
        width = Inches(self.width - 2)
        height = Inches(2.0)
        
        title_box = slide.shapes.add_textbox(left, top, width, height)
        tf = title_box.text_frame
        
        p = tf.paragraphs[0]
        p.text = "Network Physical Topology Diagram"
        p.font.size = Pt(60)
        p.font.bold = True
        p.font.color.rgb = RGBColor(0x1A, 0x23, 0x7E)
        p.alignment = PP_ALIGN.CENTER
        
        p2 = tf.add_paragraph()
        p2.text = f"CDP/LLDP Neighbor Data | {stats['total_devices']} Devices | {stats['total_connections']} Connections"
        p2.font.size = Pt(32)
        p2.font.color.rgb = RGBColor(0x66, 0x66, 0x66)
        p2.alignment = PP_ALIGN.CENTER
    
    def _draw_connections_routed(self, slide, topology: TopologyBuilder, 
                                  positions: Dict[str, Tuple[float, float]], 
                                  device_shapes: Dict[str, Any],
                                  line_router: LineRouter):
        """Draw connection lines that route AROUND device boxes"""
        drawn_edges = set()
        
        for local, remote, data in topology.graph.edges(data=True):
            if (remote, local) in drawn_edges:
                continue
            drawn_edges.add((local, remote))
            
            if local not in positions or remote not in positions:
                continue
            
            # Get routed path that avoids other devices
            path = line_router.route_line(local, remote)
            
            # Draw the path as connected line segments
            self._draw_path(slide, path)
            
            # Add label at path midpoint
            connections = data.get('connections', [])
            if connections:
                mid_point = line_router.get_path_midpoint(path)
                self._add_line_label(slide, mid_point[0], mid_point[1], connections)
    
    def _draw_path(self, slide, path: List[Tuple[float, float]]):
        """Draw a multi-segment path as connected lines"""
        for i in range(len(path) - 1):
            x1, y1 = path[i]
            x2, y2 = path[i + 1]
            
            connector = slide.shapes.add_connector(
                MSO_CONNECTOR.STRAIGHT,
                Inches(x1), Inches(y1),
                Inches(x2), Inches(y2)
            )
            connector.line.color.rgb = RGBColor(0x55, 0x55, 0x55)
            connector.line.width = Pt(2)
    
    def _add_line_label(self, slide, x, y, connections):
        """Add a compact label at the given position - shows source port even if remote unknown"""
        
        def is_mac_address(port: str) -> bool:
            """Check if port looks like a MAC address"""
            p = port.lower().strip()
            if re.match(r'^([0-9a-f]{2}[:\-]){5}[0-9a-f]{2}$', p):
                return True
            if re.match(r'^[0-9a-f]{12}$', p):
                return True
            return False
        
        def is_valid_port(port: str) -> bool:
            """Check if port is a valid, displayable port name"""
            if not port or port.lower() in ['unknown', 'n/a', '']:
                return False
            if is_mac_address(port):
                return False
            return True
        
        # Get first valid port info
        label_text = None
        for conn in connections:
            lp, rp = conn.local_port, conn.remote_port
            
            local_valid = is_valid_port(lp)
            remote_valid = is_valid_port(rp)
            
            if local_valid and remote_valid:
                # Both ports known - show both
                label_text = f"{lp}↔{rp}"
                break
            elif local_valid:
                # Only local port known - show just that with arrow
                label_text = f"{lp}→"
                break
            elif remote_valid:
                # Only remote port known
                label_text = f"→{rp}"
                break
        
        if not label_text:
            return
        
        # IMPROVED: Larger font, tighter box
        font_size = 14
        
        # Calculate box size based on text length
        char_width = 0.085
        text_width = len(label_text) * char_width
        
        # Minimum width, add small padding
        lw = max(1.0, text_width + 0.15)
        lh = 0.35  # Height for single line at 14pt
        
        label_box = slide.shapes.add_textbox(
            Inches(x - lw/2),
            Inches(y - lh/2),
            Inches(lw),
            Inches(lh)
        )
        
        label_box.fill.solid()
        label_box.fill.fore_color.rgb = RGBColor(0xFF, 0xFF, 0xE0)  # Light yellow
        label_box.line.color.rgb = RGBColor(0x66, 0x66, 0x66)
        label_box.line.width = Pt(1)
        
        tf = label_box.text_frame
        tf.word_wrap = False
        # Minimal margins for tight fit
        tf.margin_top = Inches(0.03)
        tf.margin_bottom = Inches(0.03)
        tf.margin_left = Inches(0.05)
        tf.margin_right = Inches(0.05)
        
        p = tf.paragraphs[0]
        p.text = label_text
        p.font.size = Pt(font_size)
        p.font.color.rgb = RGBColor(0x00, 0x00, 0x00)
        p.font.bold = True  # Make it bolder for readability
        p.alignment = PP_ALIGN.CENTER
    
    def _draw_devices(self, slide, topology: TopologyBuilder, positions: Dict[str, Tuple[float, float]]) -> Dict[str, Any]:
        """Draw device rectangles and return shape references for connecting"""
        device_shapes = {}  # hostname -> shape
        
        for hostname, (x, y) in positions.items():
            device = topology.devices.get(hostname)
            if not device:
                device = Device(hostname=hostname)
            
            color = self.DEVICE_COLORS.get(device.device_type, self.DEVICE_COLORS['Unknown'])
            
            shape = slide.shapes.add_shape(
                MSO_SHAPE.ROUNDED_RECTANGLE,
                Inches(x),
                Inches(y),
                Inches(self.device_width),
                Inches(self.device_height)
            )
            
            # Store reference for connector attachment
            device_shapes[hostname] = shape
            
            shape.fill.solid()
            shape.fill.fore_color.rgb = color
            shape.line.color.rgb = RGBColor(0x20, 0x20, 0x20)
            shape.line.width = Pt(4)
            
            tf = shape.text_frame
            tf.word_wrap = True
            tf.anchor = MSO_ANCHOR.MIDDLE
            
            p = tf.paragraphs[0]
            p.text = device.get_display_name()
            p.font.size = Pt(32)
            p.font.bold = True
            p.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
            p.alignment = PP_ALIGN.CENTER
            
            p2 = tf.add_paragraph()
            p2.text = device.device_type
            p2.font.size = Pt(22)
            p2.font.color.rgb = RGBColor(0xE0, 0xE0, 0xE0)
            p2.alignment = PP_ALIGN.CENTER
            
            if device.ip_address:
                p3 = tf.add_paragraph()
                p3.text = device.ip_address
                p3.font.size = Pt(18)
                p3.font.color.rgb = RGBColor(0xCC, 0xCC, 0xCC)
                p3.alignment = PP_ALIGN.CENTER
        
        return device_shapes
    
    def _add_legend(self, slide, topology: TopologyBuilder):
        """Add a legend showing device type colors - positioned in top-right to avoid overlap"""
        stats = topology.get_statistics()
        device_types = stats['device_types']
        
        # Position legend in TOP-RIGHT corner to avoid device overlap
        legend_width = Inches(7)
        legend_height = Inches(6)
        legend_x = Inches(self.width - 8)  # Right side
        legend_y = Inches(3)  # Below title
        
        legend_bg = slide.shapes.add_shape(
            MSO_SHAPE.ROUNDED_RECTANGLE,
            legend_x,
            legend_y,
            legend_width,
            legend_height
        )
        legend_bg.fill.solid()
        legend_bg.fill.fore_color.rgb = RGBColor(0xF5, 0xF5, 0xF5)
        legend_bg.line.color.rgb = RGBColor(0xCC, 0xCC, 0xCC)
        
        title_box = slide.shapes.add_textbox(
            legend_x + Inches(0.3),
            legend_y + Inches(0.2),
            legend_width - Inches(0.6),
            Inches(0.7)
        )
        tf = title_box.text_frame
        p = tf.paragraphs[0]
        p.text = "Device Types"
        p.font.size = Pt(28)
        p.font.bold = True
        p.font.color.rgb = RGBColor(0x33, 0x33, 0x33)
        
        y_offset = 1.0
        for device_type, count in sorted(device_types.items()):
            if count == 0:
                continue
            
            color = self.DEVICE_COLORS.get(device_type, self.DEVICE_COLORS['Unknown'])
            
            color_box = slide.shapes.add_shape(
                MSO_SHAPE.RECTANGLE,
                legend_x + Inches(0.4),
                legend_y + Inches(y_offset),
                Inches(0.7),
                Inches(0.5)
            )
            color_box.fill.solid()
            color_box.fill.fore_color.rgb = color
            color_box.line.color.rgb = RGBColor(0x50, 0x50, 0x50)
            
            label_box = slide.shapes.add_textbox(
                legend_x + Inches(1.3),
                legend_y + Inches(y_offset),
                Inches(5.0),
                Inches(0.5)
            )
            tf = label_box.text_frame
            p = tf.paragraphs[0]
            p.text = f"{device_type} ({count})"
            p.font.size = Pt(22)
            p.font.color.rgb = RGBColor(0x33, 0x33, 0x33)
            
            y_offset += 0.7


# =============================================================================
# Main Functions
# =============================================================================

def scan_show_tech_files(input_dir: str) -> Tuple[List[Path], List[Path], List[Path]]:
    """
    Scan directory for show-tech output files and Meraki JSON files.
    Checks both the input directory and an 'output' subdirectory if it exists.
    
    Returns:
        Tuple of (show_tech_files, meraki_topology_files, meraki_device_files)
    """
    input_path = Path(input_dir)
    
    if not input_path.exists():
        logger.error(f"Input directory does not exist: {input_dir}")
        return [], [], []
    
    show_tech_files = []
    meraki_topology_files = []
    meraki_device_files = []
    
    # Directories to exclude from show-tech search (API raw output)
    exclude_dirs = {'Meraki_Raw_Output', 'CatalystCenter_Raw_Output', 'Mist_Raw_Output'}
    
    # Paths to scan - check both input dir and output subdir
    paths_to_scan = [input_path]
    output_subdir = input_path / 'output'
    if output_subdir.exists() and output_subdir.is_dir():
        paths_to_scan.append(output_subdir)
    
    # Scan for show-tech txt files
    for scan_path in paths_to_scan:
        for txt_file in scan_path.rglob("*.txt"):
            # Skip files in API raw output directories
            if any(excl in txt_file.parts for excl in exclude_dirs):
                continue
            # Skip if already added
            if txt_file in show_tech_files:
                continue
            # Skip known non-show-tech files
            filename_lower = txt_file.name.lower()
            if any(skip in filename_lower for skip in ['credentials', 'config', 'readme', 'license', 'changelog']):
                continue
            # Only include files that look like show-tech output
            # Either have 'show-tech' in name OR are in a category subfolder (Router, Switch, etc)
            if 'show-tech' in filename_lower:
                show_tech_files.append(txt_file)
            elif txt_file.parent.name in ['Router', 'Switch', 'Firewall', 'WLC', 'Access_Point', 'Uncategorized']:
                show_tech_files.append(txt_file)
    
    # Scan for Meraki JSON files
    meraki_dirs_to_check = [
        input_path / 'Meraki_Raw_Output',
        input_path / 'output' / 'Meraki_Raw_Output',
    ]
    
    for meraki_dir in meraki_dirs_to_check:
        if meraki_dir.exists():
            for json_file in meraki_dir.glob("*.json"):
                filename_lower = json_file.name.lower()
                if 'topology' in filename_lower or 'discovery' in filename_lower:
                    if json_file not in meraki_topology_files:
                        meraki_topology_files.append(json_file)
                elif 'devices' in filename_lower and 'statuses' not in filename_lower:
                    if json_file not in meraki_device_files:
                        meraki_device_files.append(json_file)
    
    logger.info(f"Found {len(show_tech_files)} show-tech files, {len(meraki_topology_files)} Meraki topology files, {len(meraki_device_files)} Meraki device files")
    return show_tech_files, meraki_topology_files, meraki_device_files


def build_topology_from_files(show_tech_files: List[Path], 
                              meraki_topology_files: List[Path],
                              meraki_device_files: List[Path]) -> TopologyBuilder:
    """Build topology from all data sources"""
    topology = TopologyBuilder()
    
    # Step 0: Build MAC lookup from Meraki devices inventory FIRST
    # This allows us to resolve MAC addresses in CDP to real device names
    all_meraki_devices = []
    combined_mac_lookup = {}
    
    for filepath in meraki_device_files:
        devices, mac_lookup = MerakiTopologyParser.parse_devices_json(filepath)
        all_meraki_devices.extend(devices)
        combined_mac_lookup.update(mac_lookup)
    
    # Set the MAC lookup in topology builder so it can resolve MACs
    topology.set_mac_lookup(combined_mac_lookup)
    
    # Step 1: Parse show-tech files (CLI data with CDP/LLDP)
    for filepath in show_tech_files:
        device, connections = CDPLLDPParser.parse_file(filepath)
        
        # Add device that we collected from (it has show-tech data)
        if device:
            topology.add_device(device)
        
        # Add connections (MACs will be resolved using lookup)
        for conn in connections:
            topology.add_connection(conn)
    
    # Step 2: Parse Meraki topology data (for connections)
    for filepath in meraki_topology_files:
        devices, connections = MerakiTopologyParser.parse_file(filepath)
        
        # Add connections
        for conn in connections:
            topology.add_connection(conn)
        
        # Add devices that are switches with ports (from topology file)
        for device in devices:
            topology.add_device(device)
    
    # Step 3: Enrich existing devices with info from Meraki device inventory
    # Only update devices that already exist in the topology (have connections)
    for device in all_meraki_devices:
        hostname_norm = Device.normalize_hostname(device.hostname)
        if hostname_norm in topology.devices:
            topology.add_device(device)  # This will merge info
    
    return topology


def main():
    """Main entry point"""
    parser = argparse.ArgumentParser(
        description="Generate network topology diagram from show-tech files and Meraki API data",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
    python network_topology_generator_v2.py
    python network_topology_generator_v2.py --input-dir ./my_data --output topology.pptx

The script reads from the current directory (or specified --input-dir):
  - Show-tech files in category folders (Router/, Switch/, etc.)
  - Meraki API JSON files in Meraki_Raw_Output/ or output/Meraki_Raw_Output/

And creates a PowerPoint showing the physical network topology with device connections.
Duplicate connections (same link seen from both ends) are automatically deduplicated.
Lines now route AROUND device boxes instead of crossing through them.
        """
    )
    
    parser.add_argument('--input-dir', '-i', default='.',
        help='Directory containing show-tech files and Meraki_Raw_Output (default: current directory)')
    parser.add_argument('--output', '-o', default='network_topology.pptx',
        help='Output PowerPoint file (default: network_topology.pptx)')
    parser.add_argument('--export-json', help='Also export topology data as JSON file')
    
    args = parser.parse_args()
    
    print("=" * 60)
    print("Network Topology Diagram Generator v2")
    print("  (with Meraki API support)")
    print("  FIXED: Lines now route around devices, not through them")
    print("=" * 60)
    
    print(f"\n[1/4] Scanning for data files...")
    print(f"      Directory: {args.input_dir}")
    if (Path(args.input_dir) / 'output').exists():
        print(f"      Also checking: {args.input_dir}/output")
    show_tech_files, meraki_topology_files, meraki_device_files = scan_show_tech_files(args.input_dir)
    
    total_files = len(show_tech_files) + len(meraki_topology_files) + len(meraki_device_files)
    if total_files == 0:
        print("\nNo data files found!")
        print("  - Looking for show-tech .txt files (in any subdirectory)")
        print("  - Looking for Meraki JSON files in Meraki_Raw_Output/")
        print(f"\nSearched in: {args.input_dir}")
        if Path(args.input_dir) / 'output' != Path(args.input_dir):
            print(f"        and: {args.input_dir}/output")
        sys.exit(1)
    
    print(f"      Show-tech files:        {len(show_tech_files)}")
    print(f"      Meraki topology files:  {len(meraki_topology_files)}")
    print(f"      Meraki device files:    {len(meraki_device_files)}")
    
    print(f"\n[2/4] Parsing all CDP/LLDP neighbor data...")
    print(f"      (from show-tech files and Meraki API)")
    topology = build_topology_from_files(show_tech_files, meraki_topology_files, meraki_device_files)
    
    stats = topology.get_statistics()
    print(f"      Devices found: {stats['total_devices']}")
    print(f"      Connections found: {stats['total_connections']}")
    print(f"      CDP neighbors: {stats['connection_types']['CDP']}")
    print(f"      LLDP neighbors: {stats['connection_types']['LLDP']}")
    
    if stats['total_devices'] == 0:
        print("\nNo devices found. Check your input files have CDP/LLDP data.")
        sys.exit(1)
    
    print("\n      Device types:")
    for dtype, count in sorted(stats['device_types'].items()):
        if count > 0:
            print(f"        {dtype}: {count}")
    
    if args.export_json:
        print(f"\n[2.5/4] Exporting topology data to: {args.export_json}")
        export_data = {
            'devices': [
                {'hostname': d.hostname, 'ip_address': d.ip_address,
                 'device_type': d.device_type, 'vendor': d.vendor, 'model': d.model}
                for d in topology.devices.values()
            ],
            'connections': [
                {'local_device': c.local_device, 'local_port': c.local_port,
                 'remote_device': c.remote_device, 'remote_port': c.remote_port,
                 'protocol': c.protocol}
                for c in topology.connections
            ],
            'statistics': {'total_devices': stats['total_devices'],
                          'total_connections': stats['total_connections'],
                          'device_types': dict(stats['device_types']),
                          'connection_types': stats['connection_types']}
        }
        with open(args.export_json, 'w') as f:
            json.dump(export_data, f, indent=2)
    
    print(f"\n[3/4] Generating PowerPoint diagram...")
    print(f"      Slide size: auto-calculated based on topology")
    print(f"      Line routing: ENABLED (avoids crossing devices)")
    
    generator = TopologyPowerPointGenerator()
    generator.generate(topology, args.output)
    
    print(f"      Final size: {generator.width:.0f}\" x {generator.height:.0f}\"")
    
    print(f"\n[4/4] Complete!")
    print("-" * 60)
    print(f"Output file: {args.output}")
    print(f"Devices: {stats['total_devices']}")
    print(f"Connections: {stats['total_connections']}")
    print("-" * 60)


if __name__ == "__main__":
    main()