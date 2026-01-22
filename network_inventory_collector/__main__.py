#!/usr/bin/env python3
"""
Network Device Inventory Collector - Main Entry Point

Usage:
    python -m network_inventory_collector              # Run with auto-detected files
    python -m network_inventory_collector --create-samples   # Create sample files
    python -m network_inventory_collector --help            # Show help
"""

import os
import sys
import time
import logging
from pathlib import Path

try:
    from openpyxl import Workbook
    from openpyxl.styles import Font
    OPENPYXL_AVAILABLE = True
except ImportError:
    OPENPYXL_AVAILABLE = False

try:
    import requests
    REQUESTS_AVAILABLE = True
except ImportError:
    REQUESTS_AVAILABLE = False

from .models import DeviceInfo, APIDeviceInfo
from .utils.ip_utils import TriedIPManager, IPRangeParser
from .utils.credentials import read_credentials, APICredentialReader
from .utils.excel_handler import ExcelHandler
from .collector import NetworkCollector
from .api_collectors import CatalystCenterCollector, MerakiCollector, MistCollector

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def create_sample_files():
    """Create sample input files for reference"""
    if not OPENPYXL_AVAILABLE:
        print("ERROR: openpyxl library required. Install with: pip install openpyxl")
        return
    
    # Sample IP list Excel with ranges - use the default name
    wb = Workbook()
    ws = wb.active
    ws.title = "IP Addresses"
    ws['A1'] = "IP Address"
    ws['B1'] = "Notes"
    
    # Style header
    header_font = Font(bold=True)
    ws['A1'].font = header_font
    ws['B1'].font = header_font
    
    # Sample entries showing different formats
    sample_entries = [
        ("192.168.1.1", "Single IP"),
        ("192.168.1.10-192.168.1.20", "Full range notation"),
        ("10.0.0.1-50", "Short range notation (last octet)"),
        ("172.16.0.0/28", "CIDR notation (/28 = 14 hosts)"),
        ("10.1.1.1", "Another single IP"),
    ]
    
    for i, (ip_entry, note) in enumerate(sample_entries, 2):
        ws[f'A{i}'] = ip_entry
        ws[f'B{i}'] = note
    
    ws.column_dimensions['A'].width = 25
    ws.column_dimensions['B'].width = 35
    wb.save("ip_list.xlsx")  # Use default name
    
    # Sample credentials file - use the default name
    with open("credentials.txt", 'w') as f:
        f.write("# Network Device Credentials\n")
        f.write("# ===========================\n")
        f.write("# Multiple usernames supported, each with multiple passwords.\n")
        f.write("# Script tries each combination in order until one works.\n")
        f.write("#\n")
        f.write("# First user to try\n")
        f.write("username=admin\n")
        f.write("password=AdminPass1\n")
        f.write("password=AdminPass2\n")
        f.write("\n")
        f.write("# Second user to try (if admin fails)\n")
        f.write("username=readonly\n")
        f.write("password=ReadOnlyPass1\n")
        f.write("password=ReadOnlyPass2\n")
        f.write("\n")
        f.write("# Third user to try (if readonly fails)\n")
        f.write("username=netadmin\n")
        f.write("password=NetAdminPass1\n")
    
    # Sample API credentials file
    with open("api_credentials.txt", 'w') as f:
        f.write("# API Credentials for Cloud Platforms\n")
        f.write("# =====================================\n")
        f.write("# Configure sections for platforms you want to collect from.\n")
        f.write("# Delete or comment out sections you don't need.\n")
        f.write("#\n")
        f.write("# SECURITY: Keep this file secure - it contains API keys!\n")
        f.write("\n")
        f.write("# Cisco Catalyst Center (DNA Center)\n")
        f.write("# -----------------------------------\n")
        f.write("[catalyst_center]\n")
        f.write("host=dnac.example.com\n")
        f.write("username=admin\n")
        f.write("password=your-password\n")
        f.write("# verify_ssl=false  # Set to true for production\n")
        f.write("\n")
        f.write("# Cisco Meraki Dashboard\n")
        f.write("# ----------------------\n")
        f.write("# Get API key from: Dashboard > Organization > Settings > API access\n")
        f.write("# Get org_id from: Dashboard URL or API call to /organizations\n")
        f.write("[meraki]\n")
        f.write("api_key=your-meraki-api-key-here\n")
        f.write("org_id=123456789012345678  # REQUIRED - Your Meraki organization ID\n")
        f.write("\n")
        f.write("# Juniper Mist\n")
        f.write("# ------------\n")
        f.write("# Get API token from: Mist Portal > Organization > Settings > API Token\n")
        f.write("[mist]\n")
        f.write("api_token=your-mist-api-token-here\n")
        f.write("region=global  # Options: global, eu, gc1, gc2, gc3\n")
        f.write("# org_id=xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx  # Optional\n")
    
    print("Sample files created:")
    print("  - ip_list.xlsx (IP addresses with range examples)")
    print("  - credentials.txt (SSH/Telnet username/password file)")
    print("  - api_credentials.txt (API credentials for Catalyst Center, Meraki, Mist)")
    print("")
    print("Edit these files with your actual IPs and credentials, then run:")
    print("  python -m network_inventory_collector")
    print("")
    print("Supported IP formats:")
    print("  - Single IP:      192.168.1.1")
    print("  - Full range:     192.168.1.1-192.168.1.255")
    print("  - Short range:    192.168.1.1-255")
    print("  - CIDR notation:  192.168.1.0/24")
    print("")
    print("SSH/Telnet credentials format (credentials.txt):")
    print("  username=admin")
    print("  password=pass1")
    print("  password=pass2")
    print("")
    print("API credentials format (api_credentials.txt):")
    print("  [catalyst_center]")
    print("  host=dnac.example.com")
    print("  username=admin")
    print("  password=secret")
    print("")
    print("  [meraki]")
    print("  api_key=your-meraki-api-key")
    print("  org_id=123456789  # REQUIRED")
    print("")
    print("  [mist]")
    print("  api_token=your-mist-token")
    print("  region=global")


def show_help():
    """Display help message"""
    print("""
Network Device Inventory Collector
===================================

USAGE:
  python -m network_inventory_collector              # Run with auto-detected files
  python -m network_inventory_collector --create-samples   # Create sample files

AUTO-DETECTED FILES:
  IP List:      ip_list.xlsx, devices.xlsx, ips.xlsx
  Credentials:  read-only-account.txt, credentials.txt, creds.txt, passwords.txt
  API Creds:    api_credentials.txt (optional - for Catalyst Center, Meraki, Mist)

OUTPUT:
  Show-tech:    output/<Category>/<hostname>_show-tech_<timestamp>.txt
  Inventory:    device_inventory.xlsx (includes API platform tabs if configured)
  Tried IPs:    tried_ip.log (unreachable IPs - skipped on restart)

SSH/TELNET CREDENTIALS FORMAT (credentials.txt):
  username=admin
  password=Password1
  password=Password2
  secret=EnablePassword    # Optional - for enable/privileged mode
  
  username=readonly
  password=ReadOnly1
  # No secret = uses login password for enable mode

API CREDENTIALS FORMAT (api_credentials.txt):
  [catalyst_center]
  host=dnac.example.com
  username=admin
  password=secret
  
  [meraki]
  api_key=your-meraki-dashboard-api-key
  org_id=123456789  # REQUIRED - find in Dashboard URL or API

  [mist]
  api_token=your-mist-api-token
  region=global

RESUME FEATURE:
  When running against many IPs, unreachable devices are logged to tried_ip.log.
  If the script is stopped and restarted, those IPs are automatically skipped.
  This speeds up re-runs by not retrying known-unreachable devices.
  
  Note: Auth failures are NOT logged (credentials might change between runs).
  To start fresh, simply delete tried_ip.log before running.

The script will automatically:
  - Detect IP list and credentials files in current directory
  - Skip previously tried unreachable IPs (from tried_ip.log)
  - Try SSH first (with legacy cipher fallback for old devices)
  - Try Telnet if SSH fails
  - Try all username/password combinations until one works
  - Run up to 5 concurrent connections (never multiple to same IP)
  - Categorize devices (Router, Switch, Access Point, WLC, Firewall)
  - Save show-tech files in category subfolders
  - Create Excel inventory with separate tabs per category
  - Collect from Catalyst Center, Meraki, Mist if API credentials provided

SUPPORTED DEVICES (SSH/Telnet):
  Cisco IOS/IOS-XE, NX-OS, ASA, Firepower FTD, WLC (AireOS & C9800)
  Arista EOS, Juniper JunOS, HP ProCurve, Palo Alto, FortiGate
  Dell OS10/OS9, Ruckus FastIron (ICX), Extreme EXOS
  Ubiquiti EdgeSwitch/EdgeRouter/UniFi Switch/UniFi AP

SHOW TECH TIMEOUT:
  Default: 30 minutes (1800 seconds) with SSH keepalives enabled.
  Large devices (core routers, chassis switches) may take 15-30+ minutes.

SUPPORTED API PLATFORMS:
  Cisco Catalyst Center (DNA Center)
  Cisco Meraki Dashboard
  Juniper Mist
""")


def main():
    """Main function - runs with sensible defaults, no arguments required"""
    
    # Default file names to look for
    DEFAULT_IP_FILES = ['ip_list.xlsx', 'ip_list.xls', 'devices.xlsx', 'devices.xls', 'ips.xlsx']
    DEFAULT_CRED_FILES = ['read-only-account.txt', 'credentials.txt', 'creds.txt', 'password.txt', 'passwords.txt']
    DEFAULT_OUTPUT_DIR = 'output'
    DEFAULT_INVENTORY = 'device_inventory.xlsx'
    DEFAULT_TIMEOUT = 30
    DEFAULT_WORKERS = 5
    DEFAULT_SHOW_TECH_TIMEOUT = 1800  # 30 minutes - show tech can take a long time on large devices
    
    # Check for --help or --create-samples
    if len(sys.argv) > 1:
        if sys.argv[1] in ['-h', '--help']:
            show_help()
            return
        
        if sys.argv[1] == '--create-samples':
            create_sample_files()
            return
    
    print("=" * 60)
    print("Network Device Inventory Collector")
    print("=" * 60)
    
    # Auto-detect IP list file
    ip_file = None
    for filename in DEFAULT_IP_FILES:
        if os.path.exists(filename):
            ip_file = filename
            break
    
    if not ip_file:
        print("\nERROR: No IP list file found!")
        print(f"Please create one of: {', '.join(DEFAULT_IP_FILES)}")
        print("\nOr run with --create-samples to create sample files:")
        print("  python -m network_inventory_collector --create-samples")
        sys.exit(1)
    
    # Auto-detect credentials file
    cred_file = None
    for filename in DEFAULT_CRED_FILES:
        if os.path.exists(filename):
            cred_file = filename
            break
    
    if not cred_file:
        print("\nERROR: No credentials file found!")
        print(f"Please create one of: {', '.join(DEFAULT_CRED_FILES)}")
        print("\nOr run with --create-samples to create sample files:")
        print("  python -m network_inventory_collector --create-samples")
        sys.exit(1)
    
    # Check for API credentials file
    DEFAULT_API_CRED_FILES = ['api_credentials.txt', 'api_creds.txt', 'api.txt']
    api_cred_file = None
    for filename in DEFAULT_API_CRED_FILES:
        if os.path.exists(filename):
            api_cred_file = filename
            break
    
    print(f"\nAuto-detected files:")
    print(f"  IP List:      {ip_file}")
    print(f"  Credentials:  {cred_file}")
    if api_cred_file:
        print(f"  API Creds:    {api_cred_file}")
    print(f"\nOutput files:")
    print(f"  Show-tech:    {DEFAULT_OUTPUT_DIR}/<category>/")
    print(f"  Inventory:    {DEFAULT_INVENTORY}")
    
    start_time = time.time()
    api_devices = {}
    api_collection_time = 0
    
    # ==========================================================================
    # STEP 1: API-Based Collection (Catalyst Center, Meraki, Mist) - RUN FIRST
    # ==========================================================================
    if api_cred_file and REQUESTS_AVAILABLE:
        print(f"\n[1/5] Collecting from API platforms...")
        print(f"      API credentials: {api_cred_file}")
        print("-" * 60)
        
        api_start_time = time.time()
        api_credentials = APICredentialReader.read_api_credentials(api_cred_file)
        
        # Catalyst Center collection
        if 'catalyst_center' in api_credentials:
            cc_config = api_credentials['catalyst_center']
            if cc_config.get('host') and cc_config.get('username') and cc_config.get('password'):
                try:
                    print(f"  Connecting to Catalyst Center: {cc_config['host']}...")
                    cc_collector = CatalystCenterCollector(
                        host=cc_config['host'],
                        username=cc_config['username'],
                        password=cc_config['password'],
                        verify_ssl=cc_config.get('verify_ssl', '').lower() == 'true',
                        output_dir=Path(DEFAULT_OUTPUT_DIR)
                    )
                    api_devices['catalyst_center'] = cc_collector.collect_devices()
                    print(f"  Catalyst Center: {len(api_devices['catalyst_center'])} devices collected")
                except Exception as e:
                    logger.error(f"Catalyst Center collection failed: {e}")
                    print(f"  Catalyst Center: ERROR - {e}")
        
        # Meraki collection - org_id is REQUIRED
        if 'meraki' in api_credentials:
            meraki_config = api_credentials['meraki']
            api_key = meraki_config.get('api_key', '').strip()
            org_id = meraki_config.get('org_id', '').strip()
            
            logger.debug(f"Meraki config: api_key={'set' if api_key else 'missing'}, org_id={'set' if org_id else 'missing'}")
            
            if api_key and org_id:
                try:
                    print(f"  Connecting to Meraki Dashboard (org: {org_id})...")
                    meraki_collector = MerakiCollector(
                        api_key=api_key,
                        org_id=org_id,
                        output_dir=Path(DEFAULT_OUTPUT_DIR)
                    )
                    api_devices['meraki'] = meraki_collector.collect_devices()
                    print(f"  Meraki: {len(api_devices['meraki'])} devices collected")
                except Exception as e:
                    logger.error(f"Meraki collection failed: {e}")
                    print(f"  Meraki: ERROR - {e}")
                
                # Collect switch port topology discovery (separate try block)
                try:
                    print(f"  Meraki: Collecting switch port topology...")
                    topology_result = meraki_collector.collect_switch_port_topology()
                    if topology_result.get('error'):
                        print(f"  Meraki: Switch port topology ERROR - {topology_result.get('error')}")
                    else:
                        print(f"  Meraki: Switch port topology saved ({len(topology_result.get('items', []))} switches)")
                except Exception as e:
                    logger.error(f"Meraki switch port topology failed: {e}")
                    print(f"  Meraki: Switch port topology ERROR - {e}")
            elif api_key and not org_id:
                print(f"  Meraki: SKIPPED - org_id is required but missing in api_credentials.txt")
                print(f"          Add: org_id=YOUR_ORG_ID under [meraki] section")
                logger.warning("Meraki: org_id is required but not provided")
            elif not api_key:
                print(f"  Meraki: SKIPPED - api_key is missing in api_credentials.txt")
                logger.warning("Meraki: api_key is required but not provided")
        
        # Mist collection
        if 'mist' in api_credentials:
            mist_config = api_credentials['mist']
            if mist_config.get('api_token'):
                try:
                    print(f"  Connecting to Juniper Mist...")
                    mist_collector = MistCollector(
                        api_token=mist_config['api_token'],
                        region=mist_config.get('region', 'global'),
                        output_dir=Path(DEFAULT_OUTPUT_DIR)
                    )
                    api_devices['mist'] = mist_collector.collect_devices(
                        org_id=mist_config.get('org_id')
                    )
                    print(f"  Mist: {len(api_devices['mist'])} devices collected")
                except Exception as e:
                    logger.error(f"Mist collection failed: {e}")
                    print(f"  Mist: ERROR - {e}")
        
        api_collection_time = time.time() - api_start_time
        
        # Write API devices to inventory first
        if any(api_devices.values()):
            print("-" * 60)
            print(f"  Saving API inventory to: {DEFAULT_INVENTORY}")
            ExcelHandler.write_api_inventory(api_devices, DEFAULT_INVENTORY, append=False)
        
        print("-" * 60)
    elif api_cred_file and not REQUESTS_AVAILABLE:
        print(f"\n[1/5] API credentials found but 'requests' library not installed")
        print(f"      Install with: pip install requests")
    else:
        print(f"\n[1/5] No API credentials file found (optional)")
        print(f"      Create api_credentials.txt to collect from Catalyst Center, Meraki, or Mist")
    
    # ==========================================================================
    # STEP 2: Load SSH/Telnet credentials
    # ==========================================================================
    print(f"\n[2/5] Loading SSH/Telnet credentials...")
    try:
        credentials = read_credentials(cred_file)
    except Exception as e:
        print(f"\nERROR: Failed to read credentials: {e}")
        sys.exit(1)
        
    total_combinations = sum(len(passwords) for _, passwords, _ in credentials)
    print(f"      {len(credentials)} username(s), {total_combinations} total credential combination(s)")
    for username, passwords, secret in credentials:
        secret_info = " (+secret)" if secret else ""
        print(f"        - {username}: {len(passwords)} password(s){secret_info}")
    
    # ==========================================================================
    # STEP 3: Load IP addresses
    # ==========================================================================
    print(f"\n[3/5] Loading IP addresses...")
    try:
        ip_addresses = ExcelHandler.read_ip_addresses(ip_file)
    except Exception as e:
        print(f"\nERROR: Failed to read IP addresses: {e}")
        sys.exit(1)
    
    print(f"      {len(ip_addresses)} IP address(es) found")
    
    if not ip_addresses:
        print("\nERROR: No IP addresses found in input file")
        sys.exit(1)
    
    # Initialize the tried IP manager
    tried_ip_manager = TriedIPManager()
    
    # Show info about previously tried IPs
    tried_stats = tried_ip_manager.get_stats()
    if tried_stats['total_tried'] > 0:
        print(f"\n[!] Resume mode: {tried_stats['total_tried']} previously unreachable IP(s) will be skipped")
        print(f"    (Delete tried_ip.log to retry all IPs)")
    
    # ==========================================================================
    # STEP 4: SSH/Telnet Collection
    # ==========================================================================
    print(f"\n[4/5] Connecting to devices via SSH/Telnet...")
    print(f"      Settings: timeout={DEFAULT_TIMEOUT}s, workers={DEFAULT_WORKERS}, SSH+Telnet=auto")
    print(f"      Show-tech timeout: {DEFAULT_SHOW_TECH_TIMEOUT}s ({DEFAULT_SHOW_TECH_TIMEOUT//60} minutes)")
    print("-" * 60)
    
    collector = NetworkCollector(
        credentials=credentials,
        output_dir=DEFAULT_OUTPUT_DIR,
        timeout=DEFAULT_TIMEOUT,
        max_workers=DEFAULT_WORKERS,
        enable_telnet=True,       # Always try telnet as fallback
        telnet_port=23,
        ssh_port=22,
        try_legacy_ciphers=True,  # Always try legacy ciphers for old devices
        tried_ip_manager=tried_ip_manager,
        show_tech_timeout=DEFAULT_SHOW_TECH_TIMEOUT,  # 30 min for large devices
    )
    
    ssh_start_time = time.time()
    # Pass inventory file so it saves after EACH device completes
    results = collector.collect_all(ip_addresses, inventory_file=DEFAULT_INVENTORY)
    ssh_elapsed_time = time.time() - ssh_start_time
    
    # ==========================================================================
    # STEP 5: Final inventory save (in case any devices were missed)
    # ==========================================================================
    print("-" * 60)
    print(f"\n[5/5] Final inventory save to: {DEFAULT_INVENTORY}")
    ExcelHandler.write_inventory(results, DEFAULT_INVENTORY)
    
    # If we had API devices, re-append them to ensure they're included
    if any(api_devices.values()):
        ExcelHandler.write_api_inventory(api_devices, DEFAULT_INVENTORY, append=True)
    
    elapsed_time = time.time() - start_time
    
    # Summary
    success_count = sum(1 for r in results if r.status == "Success")
    partial_count = sum(1 for r in results if r.status == "Partial")
    fail_count = sum(1 for r in results if r.status == "Failed")
    skipped_count = sum(1 for r in results if r.status == "Skipped")
    
    reachable_yes = sum(1 for r in results if r.reachable == "Yes")
    reachable_no = sum(1 for r in results if r.reachable == "No")
    
    login_success = sum(1 for r in results if r.login_status == "Success")
    login_auth_fail = sum(1 for r in results if r.login_status == "Auth Failed")
    
    config_success = sum(1 for r in results if r.config_pull_status == "Success")
    config_partial = sum(1 for r in results if r.config_pull_status == "Partial")
    config_fail = sum(1 for r in results if r.config_pull_status == "Failed")
    
    showtech_success = sum(1 for r in results if r.show_tech_status == "Success")
    showtech_fail = sum(1 for r in results if r.show_tech_status == "Failed")
    
    # Category breakdown
    categories = ['Router', 'Switch', 'Access Point', 'WLC', 'Firewall', 'Uncategorized']
    category_counts = {cat: sum(1 for r in results if r.device_category == cat) for cat in categories}
    
    print("\n" + "=" * 60)
    print("COLLECTION SUMMARY")
    print("=" * 60)
    print(f"SSH/TELNET DEVICES:  {len(results)}")
    print("-" * 40)
    print("DEVICE CATEGORIES:")
    for cat in categories:
        count = category_counts[cat]
        if count > 0:
            print(f"  {cat + ':':17} {count}")
    print("-" * 40)
    print("REACHABILITY:")
    print(f"  Reachable:         {reachable_yes}")
    print(f"  Unreachable:       {reachable_no}")
    print("-" * 40)
    print("LOGIN STATUS:")
    print(f"  Successful:        {login_success}")
    print(f"  Auth Failed:       {login_auth_fail}  (reachable but wrong credentials)")
    print("-" * 40)
    print("CONFIG PULL STATUS:")
    print(f"  Successful:        {config_success}")
    print(f"  Partial:           {config_partial}")
    print(f"  Failed:            {config_fail}")
    print("-" * 40)
    print("SHOW TECH STATUS:")
    print(f"  Successful:        {showtech_success}")
    print(f"  Failed:            {showtech_fail}")
    print("-" * 40)
    print("OVERALL STATUS:")
    print(f"  Full Success:      {success_count}")
    print(f"  Partial Success:   {partial_count}")
    print(f"  Failed:            {fail_count}")
    if skipped_count > 0:
        print(f"  Skipped:           {skipped_count}  (previously tried unreachable)")
    
    # API Platform Summary
    if any(api_devices.values()):
        print("-" * 40)
        print("API PLATFORMS:")
        total_api_devices = 0
        if 'catalyst_center' in api_devices and api_devices['catalyst_center']:
            cc_count = len([d for d in api_devices['catalyst_center'] if not d.error_message or d.hostname != 'Unknown'])
            print(f"  Catalyst Center:   {cc_count}")
            total_api_devices += cc_count
        if 'meraki' in api_devices and api_devices['meraki']:
            meraki_count = len([d for d in api_devices['meraki'] if not d.error_message or d.hostname != 'Unknown'])
            print(f"  Meraki:            {meraki_count}")
            total_api_devices += meraki_count
        if 'mist' in api_devices and api_devices['mist']:
            mist_count = len([d for d in api_devices['mist'] if not d.error_message or d.hostname != 'Unknown'])
            print(f"  Mist:              {mist_count}")
            total_api_devices += mist_count
        print(f"  Total API devices: {total_api_devices}")
    
    print("-" * 40)
    print(f"Elapsed time:        {elapsed_time:.1f} seconds")
    print(f"Show-tech files:     {DEFAULT_OUTPUT_DIR}/<category>/")
    print(f"Inventory file:      {DEFAULT_INVENTORY}")
    print(f"Tried IP log:        tried_ip.log")
    print("=" * 60)
    
    # List devices with issues
    if partial_count > 0 or fail_count > 0:
        print("\nDEVICES WITH ISSUES:")
        print("-" * 60)
        for r in results:
            if r.status in ["Partial", "Failed"]:
                print(f"  {r.ip_address} [{r.device_category}]: Reachable={r.reachable}, Login={r.login_status}")
                if r.error_message:
                    error_msg = r.error_message[:60] + "..." if len(r.error_message) > 60 else r.error_message
                    print(f"    Error: {error_msg}")
        print("-" * 60)
    
    print("\nDone!")


if __name__ == "__main__":
    main()
