"""
Vendor detection based on SSH banner and command output patterns.

IMPROVED VERSION: Uses command fingerprinting to reliably detect device vendor
by trying vendor-specific commands and checking which succeed vs fail.
"""

import re
import logging
import time
from typing import Tuple, Optional, Dict, List

logger = logging.getLogger(__name__)


class VendorDetector:
    """Detect device vendor based on SSH banner and command fingerprinting"""
    
    # Vendor fingerprint definitions
    # Each vendor has commands that SHOULD work and patterns that MUST match
    # The key insight: a command that returns an error tells us what the device ISN'T
    # FAST TIMEOUTS: Most commands respond in <3 seconds if valid
    VENDOR_FINGERPRINTS = {
        'fortinet': {
            'commands': [
                ('get system status', 8),  # Fortinet responds fast
            ],
            # More specific patterns - FortiOS version format is like "FortiGate-100F v7.2.5"
            'must_match': [r'FortiOS', r'FortiGate', r'Version:\s*FortiGate', r'Forti[A-Z]'],
            'must_not_match': [r'Syntax error', r'Invalid command', r'Unknown command', r'%\s*Invalid', r'Firepower', r'Cisco'],
            'priority': 10,  # Higher priority = try first
        },
        'paloalto_panos': {
            'commands': [
                ('show system info', 8),  # Palo Alto responds fast
            ],
            'must_match': [r'model:\s*PA-', r'sw-version:', r'Palo Alto', r'PAN-OS'],
            'must_not_match': [r'Syntax error', r'Invalid command', r'Unknown command'],
            'priority': 10,
        },
        'juniper_junos': {
            'commands': [
                ('show version', 8),
            ],
            'must_match': [r'JUNOS', r'Juniper', r'Model:\s*\w+'],
            'must_not_match': [r'Syntax error', r'Invalid command'],
            'priority': 8,
        },
        'cisco_ftd': {
            'commands': [
                ('show managers', 10),  # FTD CLISH - slightly longer timeout
                ('show version', 15),   # FTD show version can be slow
            ],
            'must_match': [r'Firepower|FTD|Threat Defense|NGFW|Cisco Firepower \d+'],
            'must_not_match': [r'Syntax error', r'Invalid command'],
            # FTD managers output patterns
            'managers_match': [r'FMC', r'CDO', r'Pending', r'No managers configured', r'Type\s+:\s+Manager'],
            'priority': 7,
        },
        'cisco_asa': {
            'commands': [
                ('show version', 8),
            ],
            'must_match': [r'Cisco Adaptive Security|ASA Version|ASDM'],
            'must_not_match': [r'Firepower Threat Defense', r'FTD', r'NGFW'],  # Not FTD
            'priority': 6,
        },
        'cisco_ios': {
            'commands': [
                ('show version', 8),
            ],
            'must_match': [r'Cisco IOS|IOS Software|IOS \(tm\)|Cisco Internetwork'],
            'must_not_match': [r'NX-OS', r'Nexus', r'Adaptive Security', r'Firepower'],
            'priority': 5,
        },
        'cisco_nxos': {
            'commands': [
                ('show version', 8),
            ],
            'must_match': [r'NX-OS|Nexus|NXOS'],
            'must_not_match': [],
            'priority': 5,
        },
        'cisco_wlc': {
            'commands': [
                ('show sysinfo', 10),  # WLC primary command
            ],
            # WLC outputs include "Product Version", "Cisco Controller", "(Cisco Controller)" in banner
            'must_match': [r'Cisco Controller', r'AireOS', r'Wireless LAN Controller', 
                          r'Product Version', r'\(Cisco Controller\)', r'System Name',
                          r'AP Bundles', r'CAPWAP'],
            'must_not_match': [],
            'priority': 8,  # Higher priority - check before generic IOS
        },
        'arista_eos': {
            'commands': [
                ('show version', 8),
            ],
            'must_match': [r'Arista|EOS|vEOS'],
            'must_not_match': [],
            'priority': 5,
        },
        'hp_procurve': {
            'commands': [
                ('show version', 8),
            ],
            'must_match': [r'ProCurve|HP Switch|Aruba|ArubaOS-Switch|Image stamp'],
            'must_not_match': [],
            'priority': 5,
        },
        'dell_os10': {
            'commands': [
                ('show version', 8),
            ],
            'must_match': [r'Dell EMC.*OS10|SmartFabric|OS10 Enterprise|Dell Networking OS10'],
            'must_not_match': [],
            'priority': 5,
        },
        'dell_os9': {
            'commands': [
                ('show version', 8),
            ],
            'must_match': [r'Force10|Dell Real Time|FTOS|Dell EMC Networking OS'],
            'must_not_match': [r'OS10'],
            'priority': 5,
        },
        'ruckus_fastiron': {
            'commands': [
                ('show version', 8),
            ],
            'must_match': [r'Ruckus|ICX|FastIron|Brocade ICX'],
            'must_not_match': [],
            'priority': 5,
        },
        'extreme_exos': {
            'commands': [
                ('show version', 8),
            ],
            'must_match': [r'ExtremeXOS|EXOS|Extreme Networks|Switch Engine'],
            'must_not_match': [],
            'priority': 5,
        },
        'ubiquiti_edgeswitch': {
            'commands': [
                ('show version', 8),
            ],
            'must_match': [r'EdgeSwitch|UBNT EdgeSwitch|ES-\d+'],
            'must_not_match': [],
            'priority': 5,
        },
        'ubiquiti_edgerouter': {
            'commands': [
                ('show version', 8),
            ],
            'must_match': [r'EdgeRouter|EdgeOS|Ubiquiti.*EdgeRouter'],
            'must_not_match': [],
            'priority': 5,
        },
        'ubiquiti_unifiswitch': {
            'commands': [
                ('show version', 8),
            ],
            'must_match': [r'UniFi.*Switch|USW-|US-\d+'],
            'must_not_match': [],
            'priority': 5,
        },
        'ubiquiti_unifi_ap': {
            'commands': [
                ('info', 5),  # UniFi APs respond very fast
            ],
            'must_match': [r'Model:\s*U[A67]|UAP|Version:', r'UniFi'],
            'must_not_match': [],
            'priority': 5,
        },
    }
    
    # Error patterns that indicate a command is not valid for this device
    ERROR_PATTERNS = [
        r'%\s*Invalid',
        r'%\s*Unknown',
        r'Syntax error',
        r'Invalid command',
        r'Unknown command',
        r'Command not found',
        r'not recognized',
        r'parse error',
        r'command incomplete',
        r'Ambiguous command',
    ]
    
    @classmethod
    def _is_error_response(cls, output: str) -> bool:
        """Check if output indicates command error/not found"""
        for pattern in cls.ERROR_PATTERNS:
            if re.search(pattern, output, re.IGNORECASE):
                return True
        return False
    
    @classmethod
    def _send_command_and_wait(cls, connection, command: str, ip_address: str, 
                                timeout: int = 30) -> Tuple[str, bool]:
        """
        Send a command and wait for response.
        Returns (output, success) where success indicates command was valid.
        
        FAST MODE: Uses short sleeps and bails early on errors or prompts.
        """
        output = ""
        success = False
        
        try:
            # Clear buffer quickly
            try:
                connection.read_channel()
            except:
                pass
            time.sleep(0.2)
            
            # Send command
            connection.write_channel(command + '\n')
            
            # Read response with SHORT intervals - bail early when possible
            start_time = time.time()
            consecutive_empty = 0
            got_data = False
            
            while (time.time() - start_time) < timeout:
                time.sleep(0.3)  # Short sleep - 300ms
                new_data = connection.read_channel()
                
                if new_data:
                    output += new_data
                    consecutive_empty = 0
                    got_data = True
                    
                    # FAST BAIL: Check for error patterns immediately
                    if cls._is_error_response(new_data):
                        logger.debug(f"{ip_address}: Command '{command}' returned error - bailing fast")
                        break
                    
                    # Check for prompt (command complete)
                    if re.search(r'[\w\-\.]+[#>$%]\s*$', output) or re.search(r'>\s*$', output):
                        if len(output) > len(command) + 10:  # Got meaningful output
                            break
                else:
                    consecutive_empty += 1
                    
                    # FAST BAIL: If we got data before but now 1.5s of silence, we're done
                    if got_data and consecutive_empty >= 5:  # 5 * 0.3s = 1.5s
                        break
                    
                    # If never got data, wait up to 3s before giving up
                    if not got_data and consecutive_empty >= 10:  # 10 * 0.3s = 3s
                        break
            
            # Clean output
            output = output.replace(command, '').strip()
            
            # Check if command was successful (not an error)
            if output and len(output) > 5:
                success = not cls._is_error_response(output)
            
        except Exception as e:
            logger.debug(f"{ip_address}: Command '{command}' exception: {e}")
        
        return output, success
    
    @classmethod
    def probe_device(cls, connection, ip_address: str) -> Tuple[Optional[str], str]:
        """
        Actively probe a device to detect its vendor using fingerprinting.
        
        Strategy:
        1. Wait for CLI to be ready
        2. Try fingerprint commands for each vendor (sorted by priority)
        3. Use pattern matching on successful command output
        4. Return the best matching vendor
        
        Args:
            connection: Netmiko connection object
            ip_address: IP address for logging
            
        Returns:
            (vendor_type, collected_output) tuple
        """
        collected_output = ""
        vendor_scores: Dict[str, int] = {}
        vendor_outputs: Dict[str, str] = {}
        
        # Step 1: Wait for CLI to be ready - FAST MODE
        logger.info(f"{ip_address}: Waiting for device CLI to be ready...")
        prompt_text = ""
        cli_ready = False
        
        for attempt in range(6):  # Max ~6 seconds instead of ~24
            try:
                buffer = connection.read_channel()
                if buffer:
                    prompt_text += buffer
                    logger.debug(f"{ip_address}: Got {len(buffer)} bytes from channel")
                
                # Check if we already have a prompt
                if any(p in prompt_text for p in ['>', '#', '$', '%']):
                    # Send newline and check for prompt
                    connection.write_channel('\n')
                    time.sleep(0.5)  # Short wait
                    response = connection.read_channel()
                    prompt_text += response
                    
                    if re.search(r'[\w\-\.]+[#>]\s*$', prompt_text) or re.search(r'>\s*$', prompt_text):
                        logger.info(f"{ip_address}: CLI ready")
                        cli_ready = True
                        break
                
                time.sleep(1)  # 1 second between attempts instead of 3
            except Exception as e:
                logger.debug(f"{ip_address}: Prompt wait error: {e}")
                time.sleep(0.5)
        
        if not cli_ready:
            logger.debug(f"{ip_address}: CLI ready check inconclusive, proceeding with detection...")
        
        collected_output = prompt_text
        
        # Step 2: Check banner/prompt for obvious vendor hints
        if prompt_text:
            banner_vendor = cls._quick_detect_from_text(prompt_text)
            if banner_vendor:
                logger.info(f"{ip_address}: Quick detection from banner: {banner_vendor}")
                vendor_scores[banner_vendor] = vendor_scores.get(banner_vendor, 0) + 5
        
        # Step 3: Sort vendors by priority and try their fingerprint commands
        sorted_vendors = sorted(
            cls.VENDOR_FINGERPRINTS.items(),
            key=lambda x: x[1].get('priority', 0),
            reverse=True
        )
        
        # Track which commands we've already tried
        tried_commands = set()
        
        for vendor, fingerprint in sorted_vendors:
            logger.debug(f"{ip_address}: Trying fingerprint for {vendor}...")
            
            for command, timeout in fingerprint['commands']:
                # Skip if we already tried this command
                if command in tried_commands:
                    # But still check the cached output for this vendor's patterns
                    if command in vendor_outputs:
                        cls._check_vendor_patterns(
                            vendor, fingerprint, vendor_outputs[command], 
                            vendor_scores, ip_address
                        )
                    continue
                
                tried_commands.add(command)
                
                logger.info(f"{ip_address}: Trying '{command}'...")
                output, success = cls._send_command_and_wait(
                    connection, command, ip_address, timeout
                )
                
                if output:
                    collected_output += f"\n--- {command} ---\n{output}\n"
                    vendor_outputs[command] = output
                
                if success and output and len(output) > 10:
                    logger.debug(f"{ip_address}: Command '{command}' succeeded with {len(output)} bytes")
                    
                    # Check this vendor's patterns
                    matched = cls._check_vendor_patterns(
                        vendor, fingerprint, output, vendor_scores, ip_address
                    )
                    
                    # Also check ALL vendors' patterns against this output
                    for other_vendor, other_fp in cls.VENDOR_FINGERPRINTS.items():
                        if other_vendor != vendor:
                            cls._check_vendor_patterns(
                                other_vendor, other_fp, output, vendor_scores, ip_address
                            )
                    
                elif not success and output:
                    # Command failed - this helps eliminate this vendor
                    logger.debug(f"{ip_address}: Command '{command}' returned error for {vendor}")
                    vendor_scores[vendor] = vendor_scores.get(vendor, 0) - 3
        
        # Step 4: Determine best vendor from scores
        if vendor_scores:
            # Filter to only positive scores
            positive_scores = {v: s for v, s in vendor_scores.items() if s > 0}
            
            if positive_scores:
                best_vendor = max(positive_scores, key=positive_scores.get)
                best_score = positive_scores[best_vendor]
                
                logger.info(f"{ip_address}: Vendor scores: {vendor_scores}")
                logger.info(f"{ip_address}: Best match: {best_vendor} (score: {best_score})")
                
                # Require minimum score for confident detection
                if best_score >= 3:
                    return best_vendor, collected_output
                else:
                    logger.warning(f"{ip_address}: Low confidence score ({best_score}), may need manual verification")
                    return best_vendor, collected_output
        
        # Step 5: Fallback - try to detect from any collected output
        if collected_output:
            fallback_vendor = cls._quick_detect_from_text(collected_output)
            if fallback_vendor:
                logger.info(f"{ip_address}: Fallback detection: {fallback_vendor}")
                return fallback_vendor, collected_output
        
        logger.warning(f"{ip_address}: Could not reliably detect vendor")
        return None, collected_output
    
    @classmethod
    def _check_vendor_patterns(cls, vendor: str, fingerprint: dict, output: str,
                                scores: Dict[str, int], ip_address: str) -> bool:
        """
        Check if output matches vendor patterns and update scores.
        Returns True if positive patterns matched.
        """
        matched = False
        
        # Check must_match patterns
        for pattern in fingerprint.get('must_match', []):
            if re.search(pattern, output, re.IGNORECASE):
                scores[vendor] = scores.get(vendor, 0) + 10
                logger.debug(f"{ip_address}: Pattern '{pattern}' matched for {vendor}")
                matched = True
        
        # Check must_not_match patterns (negative evidence)
        for pattern in fingerprint.get('must_not_match', []):
            if re.search(pattern, output, re.IGNORECASE):
                scores[vendor] = scores.get(vendor, 0) - 10
                logger.debug(f"{ip_address}: Exclusion pattern '{pattern}' matched, reducing {vendor} score")
        
        # Special check for FTD managers output
        if vendor == 'cisco_ftd' and 'managers_match' in fingerprint:
            for pattern in fingerprint['managers_match']:
                if re.search(pattern, output, re.IGNORECASE):
                    scores[vendor] = scores.get(vendor, 0) + 5
                    logger.debug(f"{ip_address}: FTD managers pattern matched")
                    matched = True
        
        return matched
    
    @classmethod
    def _quick_detect_from_text(cls, text: str) -> Optional[str]:
        """Quick pattern-based detection from banner/output text"""
        
        # Ordered by specificity - more specific patterns first
        quick_patterns = [
            # Fortinet - very specific
            (r'FortiOS|FortiGate', 'fortinet'),
            
            # Palo Alto - very specific  
            (r'PAN-OS|Palo Alto', 'paloalto_panos'),
            
            # Cisco FTD - specific patterns
            (r'Firepower Threat Defense|FTD|NGFW Version|Cisco Firepower \d+', 'cisco_ftd'),
            
            # Cisco ASA (but not FTD)
            (r'Cisco Adaptive Security|ASA Version', 'cisco_asa'),
            
            # Cisco WLC - check before other Cisco devices
            (r'Cisco Controller|\(Cisco Controller\)|AireOS|Wireless LAN Controller|Product Version.*\d+\.\d+\.\d+', 'cisco_wlc'),
            
            # Cisco NX-OS (before IOS to avoid false matches)
            (r'NX-OS|Nexus', 'cisco_nxos'),
            
            # Arista
            (r'Arista|vEOS', 'arista_eos'),
            
            # Juniper
            (r'JUNOS|Juniper', 'juniper_junos'),
            
            # HP/Aruba
            (r'ProCurve|ArubaOS-Switch', 'hp_procurve'),
            
            # Dell
            (r'Dell EMC.*OS10|SmartFabric OS10', 'dell_os10'),
            (r'Force10|FTOS', 'dell_os9'),
            
            # Ruckus
            (r'Ruckus|ICX|FastIron|Brocade ICX', 'ruckus_fastiron'),
            
            # Extreme
            (r'ExtremeXOS|EXOS', 'extreme_exos'),
            
            # Ubiquiti
            (r'EdgeSwitch|UBNT EdgeSwitch', 'ubiquiti_edgeswitch'),
            (r'EdgeRouter|EdgeOS', 'ubiquiti_edgerouter'),
            (r'UniFi.*Switch|USW-', 'ubiquiti_unifiswitch'),
            (r'Model:\s*U[A67]|UAP-', 'ubiquiti_unifi_ap'),
            
            # Cisco IOS - last because it's most generic
            (r'Cisco IOS|IOS Software|IOS \(tm\)', 'cisco_ios'),
        ]
        
        for pattern, vendor in quick_patterns:
            if re.search(pattern, text, re.IGNORECASE):
                return vendor
        
        return None
    
    @classmethod
    def detect_from_output(cls, output: str) -> Optional[str]:
        """Detect vendor from command output using patterns"""
        return cls._quick_detect_from_text(output)
    
    @classmethod
    def detect_from_banner(cls, banner: str) -> Optional[str]:
        """Detect vendor from SSH banner"""
        return cls._quick_detect_from_text(banner)
