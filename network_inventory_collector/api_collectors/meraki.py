"""
Cisco Meraki Dashboard API Collector

Collects device inventory from Cisco Meraki Dashboard via REST API.
API Documentation: https://developer.cisco.com/meraki/api-v1/
"""

import json
import time
import logging
from datetime import datetime
from pathlib import Path
from typing import List, Any, Optional

try:
    import requests
    from requests.adapters import HTTPAdapter
    from urllib3.util.retry import Retry
    REQUESTS_AVAILABLE = True
except ImportError:
    REQUESTS_AVAILABLE = False

from ..models import APIDeviceInfo

logger = logging.getLogger(__name__)


class MerakiCollector:
    """
    Collect device inventory from Cisco Meraki Dashboard via REST API.
    
    API Documentation: https://developer.cisco.com/meraki/api-v1/
    """
    
    BASE_URL = "https://api.meraki.com/api/v1"
    
    # Meraki rate limits: 10 requests per second per org
    # Using conservative 5 req/sec = 0.2 sec between requests
    API_RATE_LIMIT_DELAY = 0.25  # seconds between requests
    
    def __init__(self, api_key: str, org_id: str, timeout: int = 30, output_dir: Optional[Path] = None):
        """
        Initialize Meraki API collector.
        
        Args:
            api_key: Meraki Dashboard API key
            org_id: Meraki Organization ID (required)
            timeout: API request timeout in seconds
            output_dir: Directory to save raw API output
        """
        if not REQUESTS_AVAILABLE:
            raise ImportError("requests library required for API collection. Install with: pip install requests")
        
        if not org_id:
            raise ValueError("Meraki org_id is required. Find it in Dashboard > Organization > Settings")
        
        self.api_key = api_key
        self.org_id = org_id
        self.timeout = timeout
        self.output_dir = output_dir
        self.session = self._create_session()
    
    def _create_session(self) -> 'requests.Session':
        """Create a requests session with retry logic"""
        session = requests.Session()
        session.headers.update({
            'X-Cisco-Meraki-API-Key': self.api_key,
            'Content-Type': 'application/json'
        })
        retry = Retry(total=3, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504])
        adapter = HTTPAdapter(max_retries=retry)
        session.mount('https://', adapter)
        return session
    
    def _save_raw_output(self, endpoint_name: str, data: Any):
        """Save raw API response to file"""
        if not self.output_dir:
            return
        
        try:
            raw_dir = self.output_dir / "Meraki_Raw_Output"
            raw_dir.mkdir(parents=True, exist_ok=True)
            
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            safe_name = endpoint_name.replace('/', '_').replace(' ', '_')
            filepath = raw_dir / f"{safe_name}_{timestamp}.json"
            
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2)
            
            logger.info(f"Meraki: Saved raw output to {filepath}")
        except Exception as e:
            logger.warning(f"Meraki: Failed to save raw output - {e}")
    
    def _api_get(self, endpoint: str, params: dict = None, save_as: str = None) -> Any:
        """Make authenticated GET request with rate limit handling"""
        url = f"{self.BASE_URL}{endpoint}"
        
        # Proactive rate limiting - don't wait for 429
        time.sleep(self.API_RATE_LIMIT_DELAY)
        
        response = self.session.get(url, params=params, timeout=self.timeout)
        
        # Handle rate limiting (in case we still hit it)
        if response.status_code == 429:
            retry_after = int(response.headers.get('Retry-After', 5))
            logger.warning(f"Meraki: Rate limited, waiting {retry_after} seconds...")
            time.sleep(retry_after)
            response = self.session.get(url, params=params, timeout=self.timeout)
        
        response.raise_for_status()
        data = response.json()
        
        # Save raw output if requested
        if save_as:
            self._save_raw_output(save_as, data)
        
        return data
    
    def _api_get_paginated(self, endpoint: str, params: dict = None, save_as: str = None) -> List[Any]:
        """Make paginated GET request, handling Meraki's Link header pagination"""
        all_results = []
        url = f"{self.BASE_URL}{endpoint}"
        
        while url:
            time.sleep(self.API_RATE_LIMIT_DELAY)
            
            response = self.session.get(url, params=params, timeout=self.timeout)
            
            if response.status_code == 429:
                retry_after = int(response.headers.get('Retry-After', 5))
                logger.warning(f"Meraki: Rate limited, waiting {retry_after} seconds...")
                time.sleep(retry_after)
                response = self.session.get(url, params=params, timeout=self.timeout)
            
            response.raise_for_status()
            data = response.json()
            
            # Handle both list and dict responses
            if isinstance(data, list):
                all_results.extend(data)
            elif isinstance(data, dict) and 'items' in data:
                all_results.extend(data.get('items', []))
            
            # Check for next page in Link header
            url = None
            params = None  # Only use params on first request
            link_header = response.headers.get('Link', '')
            if 'rel=next' in link_header:
                for link in link_header.split(','):
                    if 'rel=next' in link:
                        url = link.split(';')[0].strip('<> ')
                        break
        
        if save_as:
            self._save_raw_output(save_as, all_results)
        
        return all_results
    
    def collect_devices(self) -> List[APIDeviceInfo]:
        """Collect all devices from the specified Meraki organization."""
        devices = []
        collection_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        try:
            # Get organization name
            logger.info(f"Meraki: Fetching organization {self.org_id}...")
            try:
                org_info = self._api_get(f"/organizations/{self.org_id}", save_as="organization")
                org_name = org_info.get('name', self.org_id)
            except Exception as e:
                logger.warning(f"Meraki: Could not get org name: {e}")
                org_name = self.org_id
            
            # Try multiple endpoints - some API keys have limited permissions
            org_devices = []
            endpoints_to_try = [
                (f"/organizations/{self.org_id}/devices", "devices"),
                (f"/organizations/{self.org_id}/inventory/devices", "inventory_devices"),
                (f"/organizations/{self.org_id}/devices/statuses", "devices_statuses"),
            ]
            
            for endpoint, name in endpoints_to_try:
                try:
                    logger.info(f"Meraki: Trying endpoint: {name}...")
                    result = self._api_get(endpoint, save_as=name)
                    if result and isinstance(result, list) and len(result) > 0:
                        org_devices = result
                        logger.info(f"Meraki: Successfully fetched {len(result)} devices from {name}")
                        break
                except Exception as e:
                    logger.warning(f"Meraki: Endpoint {name} failed: {e}")
                    continue
            
            if not org_devices:
                raise Exception("All device endpoints returned empty or failed. Check API key permissions.")
            
            # Get device statuses (separate call)
            status_map = {}
            try:
                statuses = self._api_get(f"/organizations/{self.org_id}/devices/statuses", save_as="devices_statuses_detail")
                status_map = {s.get('serial'): s for s in statuses}
            except Exception as e:
                logger.debug(f"Meraki: Could not get device statuses: {e}")
            
            # Get networks for name mapping
            network_map = {}
            try:
                networks = self._api_get(f"/organizations/{self.org_id}/networks", save_as="networks")
                network_map = {n.get('id'): n.get('name', '') for n in networks}
            except Exception as e:
                logger.debug(f"Meraki: Could not get networks: {e}")
            
            for device in org_devices:
                serial = device.get('serial', '')
                status_info = status_map.get(serial, {})
                network_id = device.get('networkId', '')
                
                # Handle different response formats from different endpoints
                hostname = device.get('name') or device.get('serial') or 'Unknown'
                model = device.get('model') or device.get('productType') or 'Unknown'
                ip_address = device.get('lanIp') or device.get('ip') or status_info.get('lanIp', '')
                status = device.get('status') or status_info.get('status', 'Unknown')
                firmware = device.get('firmware') or device.get('currentVersion', {}).get('shortName', 'Unknown')
                
                info = APIDeviceInfo(
                    source="Meraki",
                    device_id=serial,
                    hostname=hostname,
                    ip_address=ip_address,
                    mac_address=device.get('mac', ''),
                    serial_number=serial,
                    model=model,
                    firmware_version=firmware if isinstance(firmware, str) else 'Unknown',
                    device_type=self._get_device_type(model),
                    status=status,
                    site=network_map.get(network_id, ''),
                    tags=', '.join(device.get('tags', [])) if device.get('tags') else '',
                    last_seen=device.get('lastReportedAt') or status_info.get('lastReportedAt', ''),
                    network_id=network_id,
                    extra_info=f"Org: {org_name}",
                    collection_time=collection_time
                )
                
                # Get public IP if available
                public_ip = device.get('publicIp') or status_info.get('publicIp', '')
                if public_ip and not info.ip_address:
                    info.ip_address = public_ip
                
                devices.append(info)
            
            logger.info(f"Meraki: Found {len(devices)} devices in '{org_name}'")
                    
        except Exception as e:
            logger.error(f"Meraki: Failed to collect devices - {e}")
            devices.append(APIDeviceInfo(
                source="Meraki",
                error_message=str(e),
                collection_time=collection_time
            ))
        
        return devices
    
    def collect_switch_port_topology(self) -> dict:
        """
        Collect switch port topology discovery information.
        
        API: GET /organizations/{organizationId}/switch/ports/topology/discovery/byDevice
        
        Returns dict with 'items' (switches with LLDP/CDP discovery) and 'meta' (pagination info)
        Note: Requires organization to have MS switches with switch license
        """
        logger.info(f"Meraki: Fetching switch port topology discovery for org {self.org_id}...")
        
        all_items = []
        endpoint = f"/organizations/{self.org_id}/switch/ports/topology/discovery/byDevice"
        url = f"{self.BASE_URL}{endpoint}"
        params = None
        meta = {}
        
        try:
            while url:
                time.sleep(self.API_RATE_LIMIT_DELAY)
                
                response = self.session.get(url, params=params, timeout=self.timeout)
                
                # Handle specific error codes with detailed error message
                if response.status_code in (400, 404):
                    try:
                        error_body = response.json()
                        error_msg = error_body.get('errors', [error_body])
                    except:
                        error_msg = response.text[:200]
                    logger.warning(f"Meraki: Switch port topology failed ({response.status_code}): {error_msg}")
                    return {'items': [], 'meta': {}, 'error': f"{response.status_code}: {error_msg}"}
                
                if response.status_code == 429:
                    retry_after = int(response.headers.get('Retry-After', 5))
                    logger.warning(f"Meraki: Rate limited, waiting {retry_after} seconds...")
                    time.sleep(retry_after)
                    response = self.session.get(url, params=params, timeout=self.timeout)
                
                response.raise_for_status()
                data = response.json()
                
                # Extract items and meta
                items = data.get('items', [])
                all_items.extend(items)
                meta = data.get('meta', {})
                
                logger.info(f"Meraki: Retrieved {len(items)} switches (total: {len(all_items)})")
                
                # Check for next page
                url = None
                params = None
                link_header = response.headers.get('Link', '')
                if 'rel=next' in link_header:
                    for link in link_header.split(','):
                        if 'rel=next' in link:
                            url = link.split(';')[0].strip('<> ')
                            break
            
            result = {
                'items': all_items,
                'meta': meta
            }
            
            # Save to dedicated file
            self._save_raw_output("switch_ports_topology_discovery_byDevice", result)
            
            logger.info(f"Meraki: Switch port topology complete - {len(all_items)} switches")
            return result
            
        except Exception as e:
            logger.error(f"Meraki: Failed to collect switch port topology - {e}")
            return {'items': [], 'meta': {}, 'error': str(e)}
    
    @staticmethod
    def _get_device_type(model: str) -> str:
        """Determine device type from model number"""
        model_upper = model.upper()
        if model_upper.startswith('MR') or model_upper.startswith('CW'):
            return 'Wireless AP'
        elif model_upper.startswith('MS'):
            return 'Switch'
        elif model_upper.startswith('MX') or model_upper.startswith('Z'):
            return 'Security Appliance'
        elif model_upper.startswith('MV'):
            return 'Camera'
        elif model_upper.startswith('MT'):
            return 'Sensor'
        elif model_upper.startswith('MG'):
            return 'Cellular Gateway'
        return 'Unknown'
