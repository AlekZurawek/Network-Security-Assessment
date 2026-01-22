"""
IP address utilities including range parsing, CIDR handling, and session tracking.
"""

import re
import ipaddress
import logging
import threading
from datetime import datetime
from pathlib import Path
from typing import Generator, List

logger = logging.getLogger(__name__)


class TriedIPManager:
    """
    Manages tracking of IPs that have been tried and are known to be unreachable.
    This allows resuming after script interruption without retrying known-bad IPs.
    
    Only IPs that timeout (unreachable) are logged - auth failures are NOT logged
    since credentials might change between runs.
    """
    
    DEFAULT_LOG_FILE = 'tried_ip.log'
    
    def __init__(self, log_file: str = None):
        self.log_file = Path(log_file or self.DEFAULT_LOG_FILE)
        self._tried_ips: set = set()
        self._lock = threading.Lock()
        self._load_tried_ips()
        self._ensure_file_exists()
    
    def _ensure_file_exists(self):
        """Create the log file with header if it doesn't exist"""
        if not self.log_file.exists():
            try:
                with open(self.log_file, 'w') as f:
                    f.write("# Unreachable IPs log - these IPs will be skipped on restart\n")
                    f.write("# Format: IP,timestamp,reason\n")
                    f.write("# Delete this file to retry all IPs\n")
            except Exception as e:
                logger.warning(f"Could not create tried IP log: {e}")
    
    def _load_tried_ips(self):
        """Load previously tried IPs from log file"""
        if self.log_file.exists():
            try:
                with open(self.log_file, 'r') as f:
                    for line in f:
                        line = line.strip()
                        # Skip comments and empty lines
                        if line and not line.startswith('#'):
                            # Format: IP,timestamp,reason
                            parts = line.split(',')
                            if parts:
                                ip = parts[0].strip()
                                if ip:
                                    self._tried_ips.add(ip)
                logger.info(f"Loaded {len(self._tried_ips)} previously tried IPs from {self.log_file}")
            except Exception as e:
                logger.warning(f"Could not load tried IPs log: {e}")
                self._tried_ips = set()
    
    def is_tried(self, ip: str) -> bool:
        """Check if an IP has already been tried (and was unreachable)"""
        return ip in self._tried_ips
    
    def mark_unreachable(self, ip: str, reason: str = "timeout"):
        """
        Mark an IP as unreachable (timeout). These IPs will be skipped on restart.
        Note: Auth failures are NOT marked - only true unreachable devices.
        """
        with self._lock:
            if ip not in self._tried_ips:
                self._tried_ips.add(ip)
                timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                try:
                    # Append to log file
                    with open(self.log_file, 'a') as f:
                        f.write(f"{ip},{timestamp},{reason}\n")
                    logger.debug(f"Marked {ip} as unreachable in {self.log_file}")
                except Exception as e:
                    logger.warning(f"Could not write to tried IP log: {e}")
    
    def get_tried_ips(self) -> set:
        """Get all IPs that have been tried"""
        return self._tried_ips.copy()
    
    def filter_untried(self, ip_list: list) -> list:
        """Filter out IPs that have already been tried, return only untried IPs"""
        untried = [ip for ip in ip_list if ip not in self._tried_ips]
        skipped = len(ip_list) - len(untried)
        if skipped > 0:
            logger.info(f"Skipping {skipped} previously tried IP(s) (unreachable)")
        return untried
    
    def clear(self):
        """Clear the tried IP log (for fresh start)"""
        with self._lock:
            self._tried_ips.clear()
            if self.log_file.exists():
                try:
                    self.log_file.unlink()
                    logger.info(f"Cleared tried IP log: {self.log_file}")
                except Exception as e:
                    logger.warning(f"Could not delete tried IP log: {e}")
    
    def get_stats(self) -> dict:
        """Get statistics about tried IPs"""
        return {
            'total_tried': len(self._tried_ips),
            'log_file': str(self.log_file)
        }


class IPSessionTracker:
    """
    Tracks active IP sessions to prevent multiple concurrent connections
    to the same IP address.
    """
    
    def __init__(self):
        self._active_sessions: set = set()
        self._lock = threading.Lock()
    
    def acquire(self, ip: str) -> bool:
        """
        Try to acquire a session for an IP.
        Returns True if successful, False if already active.
        """
        with self._lock:
            if ip in self._active_sessions:
                return False
            self._active_sessions.add(ip)
            return True
    
    def release(self, ip: str):
        """Release a session for an IP"""
        with self._lock:
            self._active_sessions.discard(ip)
    
    def is_active(self, ip: str) -> bool:
        """Check if an IP has an active session"""
        return ip in self._active_sessions


class IPRangeParser:
    """Parse IP addresses, ranges, and CIDR notation"""
    
    @staticmethod
    def parse_ip_range(range_str: str) -> Generator[str, None, None]:
        """
        Parse IP range notation (e.g., 10.0.0.1-10.0.0.255)
        Yields individual IP addresses
        """
        range_str = range_str.strip()
        
        # Match range pattern: x.x.x.x-y.y.y.y or x.x.x.x-y (short form)
        range_match = re.match(
            r'^(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})-(\d{1,3}(?:\.\d{1,3}\.\d{1,3}\.\d{1,3})?)$',
            range_str
        )
        
        if range_match:
            start_ip = range_match.group(1)
            end_part = range_match.group(2)
            
            # Check if end is just a number (short form like 10.0.0.1-255)
            if '.' not in end_part:
                # Short form: use last octet only
                start_parts = start_ip.split('.')
                end_ip = f"{start_parts[0]}.{start_parts[1]}.{start_parts[2]}.{end_part}"
            else:
                end_ip = end_part
            
            try:
                start = ipaddress.IPv4Address(start_ip)
                end = ipaddress.IPv4Address(end_ip)
                
                if start > end:
                    start, end = end, start
                
                # Limit range to prevent memory issues (max 65536 IPs per range)
                max_ips = 65536
                total_ips = int(end) - int(start) + 1
                
                if total_ips > max_ips:
                    logger.warning(f"IP range {range_str} contains {total_ips} IPs, limiting to {max_ips}")
                    end = ipaddress.IPv4Address(int(start) + max_ips - 1)
                
                current = start
                while current <= end:
                    yield str(current)
                    current = ipaddress.IPv4Address(int(current) + 1)
                return
                
            except ipaddress.AddressValueError as e:
                logger.error(f"Invalid IP range {range_str}: {e}")
                return
        
        # Not a range, return as-is if valid IP
        try:
            ipaddress.IPv4Address(range_str)
            yield range_str
        except ipaddress.AddressValueError:
            logger.warning(f"Invalid IP address: {range_str}")
    
    @staticmethod
    def parse_cidr(cidr_str: str) -> Generator[str, None, None]:
        """
        Parse CIDR notation (e.g., 10.0.0.0/24)
        Yields individual IP addresses (excluding network and broadcast)
        """
        try:
            network = ipaddress.IPv4Network(cidr_str, strict=False)
            
            # Limit to /16 networks to prevent memory issues
            if network.prefixlen < 16:
                logger.warning(f"CIDR {cidr_str} is too large (>{65536} hosts), limiting to /16")
                # Just yield the first /16 worth
                count = 0
                for ip in network.hosts():
                    if count >= 65536:
                        break
                    yield str(ip)
                    count += 1
            else:
                for ip in network.hosts():
                    yield str(ip)
                    
        except (ipaddress.AddressValueError, ipaddress.NetmaskValueError) as e:
            logger.error(f"Invalid CIDR notation {cidr_str}: {e}")
    
    @classmethod
    def expand_ip_input(cls, ip_input: str) -> List[str]:
        """
        Expand IP input which can be:
        - Single IP: 10.0.0.1
        - IP Range: 10.0.0.1-10.0.0.255 or 10.0.0.1-255
        - CIDR: 10.0.0.0/24
        
        Returns list of individual IP addresses
        """
        ip_input = ip_input.strip()
        
        if not ip_input:
            return []
        
        # Check for CIDR notation
        if '/' in ip_input:
            return list(cls.parse_cidr(ip_input))
        
        # Check for range notation
        if '-' in ip_input:
            return list(cls.parse_ip_range(ip_input))
        
        # Single IP
        try:
            ipaddress.IPv4Address(ip_input)
            return [ip_input]
        except ipaddress.AddressValueError:
            logger.warning(f"Invalid IP address: {ip_input}")
            return []
