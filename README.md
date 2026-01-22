<img width="1155" height="850" alt="image" src="https://github.com/user-attachments/assets/430c8896-bbc4-486e-940c-d11db4982bd6" />

# Network Inventory Collector

A powerful Python-based network inventory collection tool that automatically discovers device information, collects configurations, generates comprehensive reports, and creates visual network topology diagrams from multi-vendor network environments.

## Features

- **Multi-Vendor Support** - Supports Cisco, Fortinet, Palo Alto, Juniper, Arista, and many more
- **Automatic Vendor Detection** - Intelligent fingerprinting to identify device types automatically
- **Parallel Collection** - Concurrent connections for faster inventory gathering
- **Show Tech Collection** - Collects full diagnostic output for troubleshooting
- **Excel Reports** - Generates organized Excel spreadsheets with device inventory
- **Network Topology Diagrams** - Automatically generates PowerPoint topology maps from CDP/LLDP data
- **Credential Management** - Supports multiple credential sets with automatic fallback
- **API Integration** - Native support for Cisco Meraki, Mist, and Catalyst Center APIs
- **Resume Capability** - Tracks unreachable IPs to skip on subsequent runs

## Supported Vendors

| Vendor | Device Type | Status | Notes |
|--------|-------------|--------|-------|
| **Cisco** | IOS/IOS-XE Switches & Routers | ✅ Tested | Full support |
| **Cisco** | Firepower Threat Defense (FTD) | ✅ Tested | CLISH mode supported |
| **Cisco** | Wireless LAN Controller (WLC) | ✅ Tested | AireOS supported |
| **Cisco** | Meraki (API) | ✅ Tested | Dashboard API |
| **Cisco** | ASA | 🔄 Pending | Expected to work |
| **Cisco** | NX-OS | 🔄 Pending | Expected to work |
| **Fortinet** | FortiGate | ✅ Tested | Full support |
| **Palo Alto** | PAN-OS | 🔄 Pending | Expected to work |
| **Juniper** | Junos | 🔄 Pending | Expected to work |
| **Arista** | EOS | 🔄 Pending | Expected to work |
| **HP/Aruba** | ProCurve/ArubaOS-Switch | 🔄 Pending | Expected to work |
| **Dell** | OS9/OS10 | 🔄 Pending | Expected to work |
| **Ruckus** | FastIron/ICX | 🔄 Pending | Expected to work |
| **Extreme** | EXOS | 🔄 Pending | Expected to work |
| **Ubiquiti** | EdgeSwitch/EdgeRouter | 🔄 Pending | Expected to work |
| **Juniper/Mist** | Mist (API) | 🔄 Pending | Cloud API |
| **Cisco** | Catalyst Center (API) | 🔄 Pending | DNA Center API |

**Legend:** ✅ Tested | 🔄 Pending Testing | ❌ Not Supported

## Installation

### Prerequisites

- Python 3.8 or higher
- Network access to target devices (SSH/Telnet)

### Install Dependencies

```bash
# Core dependencies
pip install netmiko paramiko openpyxl requests

# For topology diagram generation
pip install python-pptx networkx
```

### Download

```bash
git clone https://github.com/AlekZurawek/Network-Security-Assessment.git
```

## Quick Start

### 1. Collect Network Inventory

```bash
python -m network_inventory_collector
```

### 2. Generate Topology Diagram

```bash
python network_topology_generator.py --input-dir ./output
```

---

## Inventory Collector

### Basic Usage

```bash
python -m network_inventory_collector
```

This will launch the interactive menu where you can configure all options.

### Command Line Options

```bash
python -m network_inventory_collector [OPTIONS]
```

| Option | Description |
|--------|-------------|
| `--ip` | Single IP address to collect from |
| `--ip-file` | File containing list of IP addresses (one per line) |
| `--subnet` | Subnet to scan (e.g., 192.168.1.0/24) |
| `--output-dir` | Directory for output files (default: `output`) |
| `--inventory-file` | Excel inventory filename (default: `device_inventory.xlsx`) |
| `--workers` | Number of parallel workers (default: 5) |
| `--timeout` | SSH connection timeout in seconds (default: 30) |
| `--enable-telnet` | Enable telnet fallback if SSH fails |

### Examples

**Collect from a single device:**
```bash
python -m network_inventory_collector --ip 192.168.1.1
```

**Collect from a list of IPs:**
```bash
python -m network_inventory_collector --ip-file devices.txt
```

**Scan a subnet with 10 parallel workers:**
```bash
python -m network_inventory_collector --subnet 10.0.0.0/24 --workers 10
```

### Input File Format

Create a text file with one IP address per line:

```
192.168.1.1
192.168.1.2
10.0.0.1
10.0.0.2
```

### Credentials Configuration

On first run, you'll be prompted to enter credentials. The tool supports multiple credential sets:

```
Credential Set 1:
  Username: admin
  Passwords: password1, password2 (comma-separated for multiple attempts)
  Enable Secret: enablepass (optional)

Add another credential set? (y/n)
```

Credentials are tried in order until one succeeds.

### Collector Output

#### Directory Structure

```
output/
├── Router/
│   └── router01_show-tech_20240122_120000.txt
├── Switch/
│   └── switch01_show-tech_20240122_120001.txt
├── Firewall/
│   ├── ftd01_show-tech_20240122_120002.txt
│   └── fortigate01_show-tech_20240122_120003.txt
├── WLC/
│   └── wlc01_show-tech_20240122_120004.txt
├── Access Point/
├── Uncategorized/
└── Meraki_Raw_Output/
    ├── network_devices.json
    └── network_topology.json

device_inventory.xlsx
tried_ip.log
```

#### Excel Inventory Report

The generated Excel file contains the following columns:

| Column | Description |
|--------|-------------|
| IP Address | Device management IP |
| Hostname | Device hostname |
| Vendor | Detected vendor (cisco_ios, fortinet, etc.) |
| Model | Hardware model |
| Serial Number | Device serial number |
| Firmware Version | Software/firmware version |
| Device Category | Router, Switch, Firewall, WLC, etc. |
| CPU Usage | Current CPU utilization |
| Memory Total | Total memory |
| Memory Used | Used memory |
| Memory % | Memory utilization percentage |
| Uptime | Device uptime |
| Status | Collection status (Success/Partial/Failed) |
| Login Status | SSH/Telnet login result |
| Enable Status | Enable mode result |
| Config Pull Status | Inventory collection result |
| Show Tech Status | Show tech-support collection result |
| Connection Method | SSH, SSH-legacy, or Telnet |
| Error Message | Any errors encountered |
| Collection Time | Timestamp of collection |
| Show Tech File | Path to saved show-tech file |

---

## Network Topology Generator

The topology generator creates visual network diagrams by parsing CDP/LLDP neighbor information from collected show-tech files and Meraki API data.

### Features

- **Automatic Discovery** - Parses CDP and LLDP neighbor tables from show-tech output
- **Meraki Integration** - Reads Meraki API JSON files for cloud-managed switch topology
- **Smart Deduplication** - Automatically removes duplicate connections (same link seen from both ends)
- **Intelligent Layout** - Uses graph algorithms to position devices logically
- **Smart Line Routing** - Connection lines route around devices, not through them
- **PowerPoint Output** - Creates editable PPTX diagrams
- **JSON Export** - Optional export of topology data for other tools

### Usage

```bash
python network_topology_generator.py [OPTIONS]
```

| Option | Description |
|--------|-------------|
| `--input-dir`, `-i` | Directory containing show-tech files (default: current directory) |
| `--output`, `-o` | Output PowerPoint file (default: `network_topology.pptx`) |
| `--export-json` | Also export topology data as JSON file |
| `--help` | Show help message |

### Examples

**Generate topology from default output directory:**
```bash
python network_topology_generator.py --input-dir ./output
```

**Specify custom output filename:**
```bash
python network_topology_generator.py -i ./output -o my_network.pptx
```

**Export topology data as JSON:**
```bash
python network_topology_generator.py -i ./output --export-json topology_data.json
```

### How It Works

1. **Scans for Data Files**
   - Show-tech `.txt` files in category folders (Router/, Switch/, Firewall/, etc.)
   - Meraki API JSON files in `Meraki_Raw_Output/` directory

2. **Parses Neighbor Data**
   - Extracts CDP neighbor entries from Cisco devices
   - Extracts LLDP neighbor entries from multi-vendor devices
   - Parses Meraki topology and device JSON files

3. **Builds Topology Graph**
   - Creates network graph with devices as nodes
   - Adds connections as edges with port information
   - Deduplicates connections seen from both endpoints

4. **Generates Diagram**
   - Calculates optimal device positions using spring layout algorithm
   - Draws device boxes color-coded by type
   - Routes connection lines around devices (not through them)
   - Labels connections with port information

### Topology Output

The generated PowerPoint contains:

- **Device Boxes** - Color-coded by device type:
  - 🟦 Blue: Routers
  - 🟩 Green: Switches  
  - 🟥 Red: Firewalls
  - 🟪 Purple: Wireless Controllers
  - 🟨 Yellow: Access Points
  - ⬜ Gray: Unknown/Other

- **Connection Lines** - Showing physical links with:
  - Local port label
  - Remote port label
  - Protocol indicator (CDP/LLDP)

- **Smart Routing** - Lines curve around device boxes instead of crossing through them

### Sample Workflow

```bash
# Step 1: Collect inventory from all devices
python -m network_inventory_collector --subnet 10.0.0.0/24

# Step 2: Generate topology diagram
python network_topology_generator.py --input-dir ./output -o network_map.pptx

# Step 3: Open network_map.pptx in PowerPoint to view/edit
```

---

## API Collectors

### Cisco Meraki

Collect inventory from Meraki Dashboard:

```python
from network_inventory_collector.api_collectors import MerakiCollector

collector = MerakiCollector(api_key="your-api-key")
devices = collector.collect_all()
```

Required: Meraki Dashboard API key with read access.

The Meraki collector also saves raw JSON files to `Meraki_Raw_Output/` which can be used by the topology generator.

### Cisco Catalyst Center (DNA Center)

```python
from network_inventory_collector.api_collectors import CatalystCenterCollector

collector = CatalystCenterCollector(
    host="dnac.example.com",
    username="admin",
    password="password"
)
devices = collector.collect_all()
```

### Juniper Mist

```python
from network_inventory_collector.api_collectors import MistCollector

collector = MistCollector(api_key="your-api-key", org_id="your-org-id")
devices = collector.collect_all()
```

---

## Advanced Configuration

### SSH Legacy Ciphers

For older devices that require legacy SSH ciphers, the tool automatically attempts fallback cipher configurations. No manual configuration required.

### Timeout Tuning

For slow or heavily loaded devices, adjust timeouts:

```bash
python -m network_inventory_collector --timeout 60 --show-tech-timeout 3600
```

### Skipping Previously Unreachable Devices

The tool maintains a `tried_ip.log` file tracking unreachable IPs. On subsequent runs, these IPs are automatically skipped. To retry all IPs, delete this file.

---

## Troubleshooting

### Common Issues

**Authentication Failures**
- Verify credentials are correct
- Check if device requires specific username format (e.g., `domain\user`)
- Ensure SSH is enabled on the device

**Timeout Errors**
- Increase timeout with `--timeout` option
- Check network connectivity to device
- Verify no firewall blocking SSH (port 22)

**Vendor Detection Issues**
- Check logs for detection scores
- Device will default to `cisco_ios` if detection fails
- Report undetected vendors as GitHub issues

**Topology Generator - No Connections Found**
- Ensure CDP/LLDP is enabled on devices
- Verify show-tech files contain `show cdp neighbors detail` or `show lldp neighbors detail` output
- Check that devices have active neighbors

### Debug Logging

Enable verbose logging by modifying the log level:

```python
import logging
logging.basicConfig(level=logging.DEBUG)
```

## File Structure

```
network-inventory-collector/
├── network_inventory_collector/
│   ├── __init__.py
│   ├── __main__.py              # CLI entry point
│   ├── collector.py             # Main collection logic
│   ├── models.py                # Data models
│   ├── detection/
│   │   ├── vendor_detector.py   # Vendor fingerprinting
│   │   └── device_categorizer.py
│   ├── parsers/
│   │   ├── cisco/
│   │   ├── fortinet/
│   │   └── ...
│   ├── commands/
│   │   └── command_sets.py      # Vendor-specific commands
│   ├── api_collectors/
│   │   ├── meraki.py
│   │   ├── mist.py
│   │   └── catalyst_center.py
│   └── utils/
│       ├── excel_handler.py
│       ├── credentials.py
│       └── ip_utils.py
├── network_topology_generator.py # Topology diagram generator
├── README.md
└── requirements.txt
```

---

## License

MIT License - See LICENSE file for details.

## Acknowledgments

- Built with [Netmiko](https://github.com/ktbyers/netmiko) for SSH connectivity
- Uses [OpenPyXL](https://openpyxl.readthedocs.io/) for Excel generation
- Uses [python-pptx](https://python-pptx.readthedocs.io/) for PowerPoint generation
- Uses [NetworkX](https://networkx.org/) for graph layout algorithms
