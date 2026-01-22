<img width="1155" height="850" alt="image" src="https://github.com/user-attachments/assets/430c8896-bbc4-486e-940c-d11db4982bd6" />

# Network Inventory Collector

A powerful Python-based network inventory collection tool that automatically discovers device information, collects configurations, and generates comprehensive reports from multi-vendor network environments.

## Features

- **Multi-Vendor Support** - Supports Cisco, Fortinet, Palo Alto, Juniper, Arista, and many more
- **Automatic Vendor Detection** - Intelligent fingerprinting to identify device types automatically
- **Parallel Collection** - Concurrent connections for faster inventory gathering
- **Show Tech Collection** - Collects full diagnostic output for troubleshooting
- **Excel Reports** - Generates organized Excel spreadsheets with device inventory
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
pip install netmiko paramiko openpyxl requests
```

### Download

```bash
git clone https://github.com/yourusername/network-inventory-collector.git
cd network-inventory-collector
```

## Usage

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

## Output

### Directory Structure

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
└── Uncategorized/

device_inventory.xlsx
tried_ip.log
```

### Excel Inventory Report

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

### Show Tech Files

Full diagnostic output is saved to text files organized by device category. These files contain:

- Running configuration
- Hardware inventory
- Interface status
- Routing tables
- System logs
- And more (varies by vendor)

## API Collectors

### Cisco Meraki

Collect inventory from Meraki Dashboard:

```python
from network_inventory_collector.api_collectors import MerakiCollector

collector = MerakiCollector(api_key="your-api-key")
devices = collector.collect_all()
```

Required: Meraki Dashboard API key with read access.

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

### Debug Logging

Enable verbose logging by modifying the log level:

```python
import logging
logging.basicConfig(level=logging.DEBUG)
```

### Adding New Vendor Support

1. Add vendor patterns to `detection/vendor_detector.py`
2. Create parser in `parsers/{vendor}/`
3. Add commands to `commands/command_sets.py`
4. Test thoroughly

## License

MIT License - See LICENSE file for details.

## Acknowledgments

- Built with [Netmiko](https://github.com/ktbyers/netmiko) for SSH connectivity
- Uses [OpenPyXL](https://openpyxl.readthedocs.io/) for Excel generation
