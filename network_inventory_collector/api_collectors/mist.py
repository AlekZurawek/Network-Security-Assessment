"""
Juniper Mist API Collector

Collects device inventory from Juniper Mist via REST API.
API Documentation: https://api.mist.com/api/v1/docs/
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


class MistCollector:
    """
    Collect device inventory from Juniper Mist via REST API.
    
    API Documentation: https://api.mist.com/api/v1/docs/
    """
    
    # Mist regional API endpoints
    REGIONAL_URLS = {
        'global': 'https://api.mist.com',
        'eu': 'https://api.eu.mist.com',
        'gc1': 'https://api.gc1.mist.com',
        'gc2': 'https://api.gc2.mist.com',
        'gc3': 'https://api.gc3.mist.com',
    }
    
    # Mist rate limit: 5000 requests per hour = ~1.4/sec
    # Using conservative 1 req/sec = 1 sec between requests
    API_RATE_LIMIT_DELAY = 0.5  # seconds between requests
    
    def __init__(self, api_token: str, region: str = 'global', timeout: int = 30, output_dir: Optional[Path] = None):
        """
        Initialize Mist API collector.
        
        Args:
            api_token: Mist API token
            region: Mist cloud region ('global', 'eu', 'gc1', 'gc2', 'gc3')
            timeout: API request timeout in seconds
            output_dir: Directory to save raw API output
        """
        if not REQUESTS_AVAILABLE:
            raise ImportError("requests library required for API collection. Install with: pip install requests")
        
        self.api_token = api_token
        self.base_url = self.REGIONAL_URLS.get(region.lower(), self.REGIONAL_URLS['global'])
        self.timeout = timeout
        self.output_dir = output_dir
        self.session = self._create_session()
    
    def _create_session(self) -> 'requests.Session':
        """Create a requests session with retry logic"""
        session = requests.Session()
        session.headers.update({
            'Authorization': f'Token {self.api_token}',
            'Content-Type': 'application/json'
        })
        retry = Retry(total=3, backoff_factor=0.5, status_forcelist=[429, 500, 502, 503, 504])
        adapter = HTTPAdapter(max_retries=retry)
        session.mount('https://', adapter)
        return session
    
    def _save_raw_output(self, endpoint_name: str, data: Any):
        """Save raw API response to file"""
        if not self.output_dir:
            return
        
        try:
            raw_dir = self.output_dir / "Mist_Raw_Output"
            raw_dir.mkdir(parents=True, exist_ok=True)
            
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            safe_name = endpoint_name.replace('/', '_').replace(' ', '_')
            filepath = raw_dir / f"{safe_name}_{timestamp}.json"
            
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2)
            
            logger.info(f"Mist: Saved raw output to {filepath}")
        except Exception as e:
            logger.warning(f"Mist: Failed to save raw output - {e}")
    
    def _api_get(self, endpoint: str, params: dict = None, save_as: str = None) -> Any:
        """Make authenticated GET request with rate limiting"""
        url = f"{self.base_url}{endpoint}"
        
        # Proactive rate limiting
        time.sleep(self.API_RATE_LIMIT_DELAY)
        
        response = self.session.get(url, params=params, timeout=self.timeout)
        
        # Handle rate limiting (429)
        if response.status_code == 429:
            retry_after = int(response.headers.get('Retry-After', 5))
            logger.warning(f"Mist: Rate limited, waiting {retry_after} seconds...")
            time.sleep(retry_after)
            response = self.session.get(url, params=params, timeout=self.timeout)
        
        response.raise_for_status()
        data = response.json()
        
        # Save raw output if requested
        if save_as:
            self._save_raw_output(save_as, data)
        
        return data
    
    def collect_devices(self, org_id: str = None) -> List[APIDeviceInfo]:
        """
        Collect all devices from Mist.
        
        Args:
            org_id: Optional organization ID. If not provided, collects from all orgs.
        """
        devices = []
        collection_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        try:
            # Get organizations (called "orgs" in Mist)
            if org_id:
                orgs = [{'id': org_id, 'name': 'Specified Org'}]
            else:
                logger.info("Mist: Fetching organizations...")
                result = self._api_get("/api/v1/self/orgs", save_as="organizations")
                orgs = result if isinstance(result, list) else []
                logger.info(f"Mist: Found {len(orgs)} organization(s)")
            
            for org in orgs:
                current_org_id = org.get('id')
                org_name = org.get('name', '')
                
                try:
                    # Get sites in org
                    sites = self._api_get(f"/api/v1/orgs/{current_org_id}/sites", save_as=f"sites_{org_name}")
                    site_map = {s.get('id'): s.get('name', '') for s in sites}
                    
                    # Get all device types
                    device_types = [
                        ('devices', 'AP'),  # Access Points
                        ('devices/switch', 'Switch'),  # Switches (if EX integration)
                        ('devices/gateway', 'Gateway'),  # Gateways (SRX)
                    ]
                    
                    for endpoint_suffix, dev_type in device_types:
                        try:
                            logger.info(f"Mist: Fetching {dev_type}s for org '{org_name}'...")
                            org_devices = self._api_get(f"/api/v1/orgs/{current_org_id}/inventory", 
                                                        save_as=f"inventory_{org_name}")
                            
                            for device in org_devices:
                                site_id = device.get('site_id', '')
                                
                                info = APIDeviceInfo(
                                    source="Mist",
                                    device_id=device.get('id', ''),
                                    hostname=device.get('name', device.get('serial', 'Unknown')),
                                    ip_address=device.get('ip', ''),
                                    mac_address=device.get('mac', ''),
                                    serial_number=device.get('serial', 'Unknown'),
                                    model=device.get('model', 'Unknown'),
                                    firmware_version=device.get('version', 'Unknown'),
                                    device_type=device.get('type', dev_type),
                                    status='connected' if device.get('connected', False) else 'disconnected',
                                    site=site_map.get(site_id, ''),
                                    network_id=site_id,
                                    extra_info=f"Org: {org_name}",
                                    collection_time=collection_time
                                )
                                
                                # Avoid duplicates
                                if not any(d.serial_number == info.serial_number and d.serial_number != 'Unknown' 
                                          for d in devices):
                                    devices.append(info)
                            
                        except requests.exceptions.HTTPError as e:
                            if e.response.status_code == 404:
                                # Endpoint not available (e.g., no switch license)
                                continue
                            raise
                    
                    logger.info(f"Mist: Found {len([d for d in devices if org_name in d.extra_info])} devices in '{org_name}'")
                    
                except Exception as e:
                    logger.error(f"Mist: Failed to get devices for org '{org_name}' - {e}")
                    
        except Exception as e:
            logger.error(f"Mist: Failed to collect devices - {e}")
            devices.append(APIDeviceInfo(
                source="Mist",
                error_message=str(e),
                collection_time=collection_time
            ))
        
        return devices
