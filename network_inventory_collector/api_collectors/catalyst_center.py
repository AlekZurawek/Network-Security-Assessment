"""
Cisco Catalyst Center (DNA Center) API Collector

Collects device inventory from Cisco Catalyst Center via REST API.
API Documentation: https://developer.cisco.com/docs/dna-center/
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


class CatalystCenterCollector:
    """
    Collect device inventory from Cisco Catalyst Center (DNA Center) via REST API.
    
    API Documentation: https://developer.cisco.com/docs/dna-center/
    """
    
    # Rate limit: 5 requests per second (conservative)
    API_RATE_LIMIT_DELAY = 0.25  # seconds between requests
    
    def __init__(self, host: str, username: str, password: str, 
                 verify_ssl: bool = False, timeout: int = 30, output_dir: Optional[Path] = None):
        """
        Initialize Catalyst Center API collector.
        
        Args:
            host: Catalyst Center hostname/IP (e.g., "dnac.example.com")
            username: API username
            password: API password
            verify_ssl: Whether to verify SSL certificates
            timeout: API request timeout in seconds
            output_dir: Directory to save raw API output
        """
        if not REQUESTS_AVAILABLE:
            raise ImportError("requests library required for API collection. Install with: pip install requests")
        
        self.base_url = f"https://{host}"
        self.username = username
        self.password = password
        self.verify_ssl = verify_ssl
        self.timeout = timeout
        self.output_dir = output_dir
        self.token = None
        self.session = self._create_session()
        
        # Suppress SSL warnings if not verifying
        if not verify_ssl:
            import urllib3
            urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
    
    def _create_session(self) -> 'requests.Session':
        """Create a requests session with retry logic"""
        session = requests.Session()
        retry = Retry(total=3, backoff_factor=0.5, status_forcelist=[500, 502, 503, 504])
        adapter = HTTPAdapter(max_retries=retry)
        session.mount('https://', adapter)
        session.mount('http://', adapter)
        return session
    
    def _save_raw_output(self, endpoint_name: str, data: Any):
        """Save raw API response to file"""
        if not self.output_dir:
            return
        
        try:
            raw_dir = self.output_dir / "CatalystCenter_Raw_Output"
            raw_dir.mkdir(parents=True, exist_ok=True)
            
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            safe_name = endpoint_name.replace('/', '_').replace(' ', '_')
            filepath = raw_dir / f"{safe_name}_{timestamp}.json"
            
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2)
            
            logger.info(f"Catalyst Center: Saved raw output to {filepath}")
        except Exception as e:
            logger.warning(f"Catalyst Center: Failed to save raw output - {e}")
    
    def _authenticate(self) -> bool:
        """Authenticate and get token"""
        try:
            url = f"{self.base_url}/dna/system/api/v1/auth/token"
            response = self.session.post(
                url,
                auth=(self.username, self.password),
                verify=self.verify_ssl,
                timeout=self.timeout
            )
            response.raise_for_status()
            self.token = response.json().get('Token')
            logger.info("Catalyst Center: Authentication successful")
            return True
        except Exception as e:
            logger.error(f"Catalyst Center: Authentication failed - {e}")
            return False
    
    def _api_get(self, endpoint: str, params: dict = None, save_as: str = None) -> dict:
        """Make authenticated GET request with rate limiting"""
        if not self.token:
            if not self._authenticate():
                return {}
        
        headers = {
            'X-Auth-Token': self.token,
            'Content-Type': 'application/json'
        }
        
        url = f"{self.base_url}{endpoint}"
        
        # Rate limit delay
        time.sleep(self.API_RATE_LIMIT_DELAY)
        
        response = self.session.get(
            url,
            headers=headers,
            params=params,
            verify=self.verify_ssl,
            timeout=self.timeout
        )
        
        # Handle rate limiting (429)
        if response.status_code == 429:
            retry_after = int(response.headers.get('Retry-After', 5))
            logger.warning(f"Catalyst Center: Rate limited, waiting {retry_after} seconds...")
            time.sleep(retry_after)
            response = self.session.get(
                url,
                headers=headers,
                params=params,
                verify=self.verify_ssl,
                timeout=self.timeout
            )
        
        response.raise_for_status()
        data = response.json()
        
        # Save raw output if requested
        if save_as:
            self._save_raw_output(save_as, data)
        
        return data
    
    def collect_devices(self) -> List[APIDeviceInfo]:
        """Collect all network devices from Catalyst Center"""
        devices = []
        collection_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        try:
            # Get all network devices
            logger.info("Catalyst Center: Fetching device inventory...")
            result = self._api_get("/dna/intent/api/v1/network-device", save_as="network_devices")
            
            device_list = result.get('response', [])
            logger.info(f"Catalyst Center: Found {len(device_list)} devices")
            
            for device in device_list:
                info = APIDeviceInfo(
                    source="Catalyst Center",
                    device_id=device.get('id', ''),
                    hostname=device.get('hostname', 'Unknown'),
                    ip_address=device.get('managementIpAddress', ''),
                    mac_address=device.get('macAddress', ''),
                    serial_number=device.get('serialNumber', 'Unknown'),
                    model=device.get('platformId', device.get('type', 'Unknown')),
                    firmware_version=device.get('softwareVersion', 'Unknown'),
                    device_type=device.get('family', 'Unknown'),
                    status=device.get('reachabilityStatus', 'Unknown'),
                    site=device.get('location', ''),
                    uptime=device.get('upTime', 'N/A'),
                    last_seen=device.get('lastUpdateTime', ''),
                    collection_time=collection_time
                )
                
                # Add role info
                role = device.get('role', '')
                if role:
                    info.extra_info = f"Role: {role}"
                
                devices.append(info)
            
            # Try to get site information
            try:
                sites_result = self._api_get("/dna/intent/api/v1/site", save_as="sites")
                sites = {s.get('id'): s.get('name', '') for s in sites_result.get('response', [])}
                
                # Update devices with site names
                for device in devices:
                    if device.site and device.site in sites:
                        device.site = sites[device.site]
            except Exception as e:
                logger.warning(f"Catalyst Center: Could not fetch site info - {e}")
                
        except Exception as e:
            logger.error(f"Catalyst Center: Failed to collect devices - {e}")
            devices.append(APIDeviceInfo(
                source="Catalyst Center",
                error_message=str(e),
                collection_time=collection_time
            ))
        
        return devices
