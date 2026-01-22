#!/usr/bin/env python3
"""
Network Collector - Main SSH/Telnet collection logic
=====================================================
Handles device connections, credential management, vendor detection,
inventory collection, and show-tech gathering.
"""

import re
import time
import logging
import threading
from pathlib import Path
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

from netmiko import ConnectHandler
from netmiko.exceptions import NetmikoTimeoutException, NetmikoAuthenticationException

from .models import DeviceInfo
from .utils.ip_utils import IPSessionTracker, TriedIPManager
from .utils.excel_handler import ExcelHandler
from .detection.vendor_detector import VendorDetector
from .detection.device_categorizer import DeviceCategorizer
from .commands.command_sets import CommandSets
from .parsers import OutputParser

logger = logging.getLogger(__name__)


class NetworkCollector:
    """Main class to collect device information and show-tech output"""
    
    # SSH cipher configurations to try (in order)
    SSH_CIPHER_CONFIGS = [
        # Default - let Netmiko/Paramiko use their defaults
        {},
        # Legacy devices - add older key exchange and ciphers
        {
            'conn_timeout': 30,
            'disabled_algorithms': None,  # Reset any disabled algorithms
        },
        # Very old devices - force legacy algorithms
        {
            'conn_timeout': 30,
            'global_cmd_verify': False,
        },
    ]
    
    def __init__(self, credentials: list, output_dir: str = "output",
                 timeout: int = 30, max_workers: int = 5,
                 enable_telnet: bool = False, telnet_port: int = 23,
                 ssh_port: int = 22, try_legacy_ciphers: bool = True,
                 tried_ip_manager: TriedIPManager = None,
                 show_tech_timeout: int = 1800):
        """
        Initialize the collector.
        
        Args:
            credentials: List of (username, [passwords], secret) tuples
            output_dir: Directory to save show-tech output files
            timeout: SSH connection timeout in seconds
            max_workers: Number of parallel connections (default 5)
            enable_telnet: Whether to try telnet if SSH fails
            telnet_port: Port for telnet connections (default 23)
            ssh_port: Port for SSH connections (default 22)
            try_legacy_ciphers: Whether to try legacy SSH ciphers for old devices
            tried_ip_manager: Manager for tracking tried IPs (creates default if None)
            show_tech_timeout: Timeout for show tech-support command in seconds (default 1800 = 30 min)
        """
        self.credentials = credentials
        self.output_dir = Path(output_dir)
        self.timeout = timeout
        self.max_workers = max_workers
        self.enable_telnet = enable_telnet
        self.telnet_port = telnet_port
        self.ssh_port = ssh_port
        self.try_legacy_ciphers = try_legacy_ciphers
        self.show_tech_timeout = show_tech_timeout
        self.session_tracker = IPSessionTracker()
        self.tried_ip_manager = tried_ip_manager or TriedIPManager()
        
        # Calculate total credential combinations for logging
        self.total_combinations = sum(len(passwords) for _, passwords, _ in credentials)
        
        # Create output directory structure
        self.output_dir.mkdir(parents=True, exist_ok=True)
        for category in ['Router', 'Switch', 'Access Point', 'WLC', 'Firewall', 'Uncategorized']:
            (self.output_dir / category).mkdir(exist_ok=True)
    
    def _get_ssh_connection_params(self, ip_address: str, username: str, password: str,
                                    device_type: str = 'autodetect',
                                    cipher_config: dict = None,
                                    secret: str = None) -> dict:
        """Build SSH connection parameters for Netmiko"""
        params = {
            'device_type': device_type,
            'host': ip_address,
            'username': username,
            'password': password,
            'port': self.ssh_port,
            'timeout': self.timeout,
            'banner_timeout': 30,
            'auth_timeout': 30,
            'session_timeout': 60,
            'fast_cli': False,  # Disable fast CLI for more reliable connections
        }
        
        # Add secret/enable password - if not provided, use login password
        params['secret'] = secret if secret else password
        
        # Add cipher-specific parameters if provided
        if cipher_config:
            params.update(cipher_config)
        
        return params
    
    def _get_telnet_connection_params(self, ip_address: str, username: str, password: str,
                                       device_type: str = 'cisco_ios_telnet',
                                       secret: str = None) -> dict:
        """Build telnet connection parameters"""
        # Map SSH device type to telnet device type
        telnet_type = CommandSets.TELNET_DEVICE_TYPES.get(device_type, 'cisco_ios_telnet')
        
        return {
            'device_type': telnet_type,
            'host': ip_address,
            'username': username,
            'password': password,
            'secret': secret if secret else password,  # Enable password
            'port': self.telnet_port,
            'timeout': self.timeout,
            'banner_timeout': 30,
            'auth_timeout': 30,
            'session_timeout': 60,
        }
    
    def _try_connection(self, ip_address: str, username: str, password: str, 
                        cred_index: int, secret: str = None) -> tuple:
        """
        Try to establish connection using SSH (with cipher fallbacks) and optionally telnet.
        Returns: (connection, detected_type, connection_method, error_message)
        """
        connection = None
        detected_type = None
        connection_method = None
        last_error = None
        
        # SSH cipher configs to try
        cipher_configs = self.SSH_CIPHER_CONFIGS if self.try_legacy_ciphers else [{}]
        
        # Try SSH with different cipher configurations
        for cipher_idx, cipher_config in enumerate(cipher_configs):
            try:
                device = self._get_ssh_connection_params(
                    ip_address, username, password, 'autodetect', cipher_config, secret
                )
                
                # Try autodetect first
                try:
                    connection = ConnectHandler(**device)
                    detected_type = connection.device_type
                    connection_method = f"SSH" if cipher_idx == 0 else f"SSH-legacy-{cipher_idx}"
                    logger.info(f"{ip_address}: Autodetected as {detected_type} via {connection_method}")
                    return connection, detected_type, connection_method, None
                    
                except NetmikoAuthenticationException:
                    raise  # Re-raise auth errors
                    
                except Exception as e:
                    # Try with explicit cisco_ios type
                    device['device_type'] = 'cisco_ios'
                    try:
                        connection = ConnectHandler(**device)
                        detected_type = 'cisco_ios'
                        connection_method = f"SSH" if cipher_idx == 0 else f"SSH-legacy-{cipher_idx}"
                        logger.info(f"{ip_address}: Connected as cisco_ios via {connection_method}")
                        return connection, detected_type, connection_method, None
                    except NetmikoAuthenticationException:
                        raise
                    except Exception as e2:
                        last_error = str(e2)
                        continue  # Try next cipher config
                        
            except NetmikoAuthenticationException as e:
                last_error = "Authentication failed"
                raise  # Re-raise to try next credential
                
            except NetmikoTimeoutException as e:
                last_error = "Connection timeout"
                break  # No point trying other ciphers if device is unreachable
                
            except Exception as e:
                last_error = str(e)
                continue  # Try next cipher config
        
        # Try telnet if SSH failed and telnet is enabled
        if self.enable_telnet and connection is None:
            logger.info(f"{ip_address}: SSH failed, trying telnet...")
            try:
                telnet_params = self._get_telnet_connection_params(
                    ip_address, username, password, 'cisco_ios_telnet', secret
                )
                connection = ConnectHandler(**telnet_params)
                detected_type = 'cisco_ios'  # Default for telnet
                connection_method = "Telnet"
                logger.info(f"{ip_address}: Connected via Telnet")
                return connection, detected_type, connection_method, None
                
            except NetmikoAuthenticationException:
                last_error = "Authentication failed (SSH and Telnet)"
                raise
                
            except Exception as e:
                last_error = f"SSH and Telnet failed: {e}"
        
        return connection, detected_type, connection_method, last_error
    
    def _send_command_with_paging(self, connection, command: str, ip_address: str, 
                                   timeout: int = 1800) -> str:
        """
        Send a command and handle --More-- prompts by sending spaces.
        
        PATIENT MODE: Waits longer between reads and after --More-- prompts
        to handle slow devices like FTD, older hardware, or busy systems.
        """
        output = ""
        start_time = time.time()
        
        # Patterns that indicate more output is available
        more_patterns = [
            r'--More--',
            r'--\s*More\s*--',
            r'<--- More --->',
            r'-- More --',
            r'--More--\s*$',
        ]
        more_regex = re.compile('|'.join(more_patterns), re.IGNORECASE)
        
        # Patterns that indicate command completion (device prompt)
        prompt_patterns = [
            r'\n[\w\-\.]+#\s*$',       # Cisco enable prompt: hostname#
            r'\n[\w\-\.]+>\s*$',        # Cisco user prompt: hostname>
            r'\n[\w\-\.@]+\$\s*$',      # Linux prompt: user@host$
            r'\n[\w\-\.]+%\s*$',        # Some other prompts
            r'\n>\s*$',                 # FTD simple prompt: >
            r'\nfirepower>\s*$',        # FTD specific
            r'\n[\w\-]+/[\w\-/]+>\s*$', # FTD context prompt
            r'\n[\w\-]+/[\w\-/]+#\s*$', # FTD diagnostic mode
        ]
        prompt_regex = re.compile('|'.join(prompt_patterns))
        
        try:
            # Clear any pending data in the channel first
            try:
                connection.read_channel()
            except:
                pass
            time.sleep(1)
            
            # Send the command
            connection.write_channel(command + '\n')
            
            # PATIENT: Wait longer before first read - some devices are slow to start
            time.sleep(5)
            
            pages_handled = 0
            last_output_time = time.time()
            consecutive_empty_reads = 0
            last_output_size = 0
            
            while True:
                # Check timeout
                elapsed = time.time() - start_time
                if elapsed > timeout:
                    logger.warning(f"{ip_address}: Command timed out after {elapsed:.0f}s")
                    break
                
                # Read available data
                new_data = connection.read_channel()
                
                if new_data:
                    output += new_data
                    last_output_time = time.time()
                    consecutive_empty_reads = 0
                    
                    # Log progress for long outputs
                    current_size = len(output)
                    if current_size - last_output_size > 50000:
                        logger.info(f"{ip_address}: Received {current_size:,} bytes so far...")
                        last_output_size = current_size
                    
                    # Check for --More-- prompts and send space
                    if more_regex.search(new_data):
                        pages_handled += 1
                        if pages_handled % 50 == 0:
                            logger.info(f"{ip_address}: Handled {pages_handled} pages so far...")
                        
                        # PATIENT: Wait before sending space - device may still be processing
                        time.sleep(1)
                        connection.write_channel(' ')
                        
                        # PATIENT: Wait after sending space for slow devices
                        time.sleep(2)
                        continue
                    
                    # Check if we've reached the prompt (command complete)
                    if prompt_regex.search(output):
                        logger.debug(f"{ip_address}: Detected command completion prompt")
                        break
                else:
                    # No new data
                    consecutive_empty_reads += 1
                    idle_time = time.time() - last_output_time
                    
                    # PATIENT: Wait longer between reads (3 seconds)
                    time.sleep(3)
                    
                    # PATIENT: Only assume done after 60 seconds of no data (20 empty reads)
                    if consecutive_empty_reads >= 20:
                        # Try to trigger a response
                        connection.write_channel('')
                        time.sleep(3)
                        final_check = connection.read_channel()
                        if final_check:
                            output += final_check
                            consecutive_empty_reads = 0
                            continue
                        
                        # If still no prompt after long idle, assume done
                        if prompt_regex.search(output):
                            break
                        
                        logger.info(f"{ip_address}: No output for {idle_time:.0f}s, assuming complete")
                        break
            
            if pages_handled > 0:
                logger.info(f"{ip_address}: Handled {pages_handled} --More-- pages total")
            
            # Clean up the output
            output = re.sub(r'--More--\s*', '', output)
            output = re.sub(r'\x08+\s*\x08*', '', output)  # Remove backspaces
            output = re.sub(r'^\s*' + re.escape(command) + r'\s*\n?', '', output)  # Remove command echo
            
            return output.strip()
            
        except Exception as e:
            logger.error(f"{ip_address}: Error during paged command: {e}")
            return output
    
    def _handle_enable_mode(self, connection, ip_address: str, vendor: str, 
                            successful_secret: str, device_info: DeviceInfo) -> bool:
        """
        Handle enable mode for devices that require it.
        Returns True if enable mode was successful or not required.
        """
        enable_mode_success = False
        
        # Check if vendor requires enable mode
        # NOTE: FTD CLISH does NOT have enable mode - it's already privileged at login
        vendors_requiring_enable = ['cisco_ios', 'cisco_nxos', 'cisco_asa', 
                                    'cisco_wlc', 'ruckus_fastiron', 'hp_procurve']
        
        if vendor not in vendors_requiring_enable:
            device_info.enable_status = "Not Required"
            return True
        
        try:
            # Check current privilege level
            current_priv = None
            try:
                priv_output = connection.send_command("show privilege", read_timeout=10)
                priv_match = re.search(r'privilege level is (\d+)', priv_output, re.IGNORECASE)
                if priv_match:
                    current_priv = int(priv_match.group(1))
                    logger.info(f"{ip_address}: Current privilege level: {current_priv}")
            except Exception as e:
                logger.debug(f"{ip_address}: Could not check privilege level: {e}")
            
            # If we got privilege level and it's 15, we're good
            if current_priv is not None and current_priv >= 15:
                enable_mode_success = True
                device_info.enable_status = "Success"
                logger.info(f"{ip_address}: Already at privilege level {current_priv} (enable mode)")
                return True
            
            # If privilege is low (1-14), we need to enter enable mode
            if current_priv is not None and current_priv < 15:
                logger.info(f"{ip_address}: Privilege level {current_priv} - need to enter enable mode...")
                
                # Use the secret from the successful credential
                current_secret = successful_secret
                
                # Debug: Show what secret we found (masked)
                if current_secret:
                    masked_secret = current_secret[0] + '*' * (len(current_secret) - 2) + current_secret[-1] if len(current_secret) > 2 else '***'
                    logger.info(f"{ip_address}: Using enable secret: {masked_secret} (length: {len(current_secret)})")
                else:
                    logger.warning(f"{ip_address}: No secret configured - will try login password as enable password")
                
                enable_succeeded = False
                
                # Method 1: Try Netmiko's enable() with explicit secret
                try:
                    if current_secret:
                        connection.secret = current_secret
                    connection.enable()
                    enable_succeeded = True
                    logger.debug(f"{ip_address}: Netmiko enable() completed")
                except Exception as e:
                    logger.debug(f"{ip_address}: Netmiko enable() failed: {e}")
                
                # Method 2: If that didn't work, check privilege again
                if not enable_succeeded or current_priv < 15:
                    try:
                        priv_output = connection.send_command("show privilege", read_timeout=10)
                        priv_match = re.search(r'privilege level is (\d+)', priv_output, re.IGNORECASE)
                        if priv_match:
                            new_priv = int(priv_match.group(1))
                            if new_priv >= 15:
                                enable_succeeded = True
                                current_priv = new_priv
                    except:
                        pass
                
                # Method 3: Manual enable command with password
                if not enable_succeeded or current_priv < 15:
                    logger.info(f"{ip_address}: Trying manual enable command...")
                    try:
                        enable_password = current_secret if current_secret else connection.password
                        
                        # Use write_channel for more control
                        connection.write_channel("enable\n")
                        time.sleep(0.5)
                        output = connection.read_channel()
                        logger.debug(f"{ip_address}: After 'enable': {output[:100] if output else 'empty'}")
                        
                        # Check if we got a password prompt
                        if 'assword' in output.lower():
                            connection.write_channel(f"{enable_password}\n")
                            time.sleep(0.5)
                            output = connection.read_channel()
                            logger.debug(f"{ip_address}: After password: {output[:100] if output else 'empty'}")
                        
                        # Check privilege now
                        priv_output = connection.send_command("show privilege", read_timeout=10)
                        priv_match = re.search(r'privilege level is (\d+)', priv_output, re.IGNORECASE)
                        if priv_match:
                            current_priv = int(priv_match.group(1))
                            if current_priv >= 15:
                                enable_succeeded = True
                                logger.info(f"{ip_address}: Manual enable succeeded, now level {current_priv}")
                            else:
                                logger.warning(f"{ip_address}: Manual enable failed, still level {current_priv}")
                    except Exception as e:
                        logger.debug(f"{ip_address}: Manual enable failed: {e}")
                
                # Final result
                if enable_succeeded and current_priv >= 15:
                    enable_mode_success = True
                    device_info.enable_status = "Success"
                    logger.info(f"{ip_address}: Successfully entered enable mode (level {current_priv})")
                else:
                    enable_mode_success = False
                    device_info.enable_status = "Failed"
                    logger.error(f"{ip_address}: All enable methods failed - still at level {current_priv}")
                    device_info.error_message += f"Enable mode failed: still at privilege {current_priv}; "
            else:
                # Couldn't determine privilege, try enable anyway
                logger.info(f"{ip_address}: Could not determine privilege level, attempting enable...")
                try:
                    connection.enable()
                    enable_mode_success = True
                    device_info.enable_status = "Success"
                    logger.info(f"{ip_address}: Enable mode entered")
                except Exception as e:
                    enable_mode_success = False
                    device_info.enable_status = "Failed"
                    device_info.error_message += f"Enable failed: {e}; "
                    
        except Exception as e:
            enable_mode_success = False
            device_info.enable_status = "Failed"
            logger.error(f"{ip_address}: FAILED to enter enable mode: {e}")
            device_info.error_message += f"Enable mode failed: {e}; "
        
        return enable_mode_success
    
    def _collect_inventory(self, connection, ip_address: str, vendor: str,
                           probe_output: str, device_info: DeviceInfo) -> tuple:
        """
        Collect inventory information from device.
        Returns (outputs dict, commands_succeeded, commands_failed)
        """
        commands_succeeded = 0
        commands_failed = 0
        outputs = {}
        
        # Get inventory commands for this vendor
        commands = CommandSets.INVENTORY_COMMANDS.get(vendor, CommandSets.INVENTORY_COMMANDS['cisco_ios'])
        
        # If we got version output during probing, use it
        if probe_output and len(probe_output.strip()) > 50:
            outputs['version'] = probe_output
            logger.debug(f"{ip_address}: Using version output from vendor probe")
        
        # For FTD, WLC and other problematic devices, use special handling
        use_special_method = vendor in ['cisco_ftd', 'cisco_wlc', 'cisco_wlc_ssh']
        
        for cmd_type, command in commands.items():
            # Skip version if we already have it from probing
            if cmd_type == 'version' and outputs.get('version'):
                commands_succeeded += 1
                continue
            
            if use_special_method:
                # FTD/WLC: Very careful command execution with shorter timeout
                output = self._collect_special_command(connection, ip_address, command, vendor)
                if output and len(output.strip()) > 5:
                    outputs[cmd_type] = output.strip()
                    commands_succeeded += 1
                else:
                    commands_failed += 1
            else:
                # Standard send_command method with SHORTER timeout
                try:
                    connection.read_channel()  # Clear buffer
                except:
                    pass
                time.sleep(0.3)
                
                try:
                    logger.info(f"{ip_address}: Running: {command}")
                    # Reduced from 120s to 30s - if a command takes longer, something is wrong
                    output = connection.send_command(command, read_timeout=30)
                    outputs[cmd_type] = output
                    if output and output.strip():
                        commands_succeeded += 1
                    else:
                        commands_failed += 1
                        logger.warning(f"{ip_address}: Empty output for {command}")
                except Exception as e:
                    # Fallback: Try using write_channel for problematic devices
                    if 'Pattern not detected' in str(e) or 'timed out' in str(e).lower():
                        logger.info(f"{ip_address}: Using fallback method for {command}")
                        output = self._fallback_command(connection, ip_address, command)
                        if output:
                            outputs[cmd_type] = output
                            commands_succeeded += 1
                        else:
                            commands_failed += 1
                    else:
                        outputs[cmd_type] = ""
                        commands_failed += 1
                        logger.warning(f"{ip_address}: Failed to run {command}: {e}")
        
        return outputs, commands_succeeded, commands_failed
    
    def _collect_special_command(self, connection, ip_address: str, command: str, vendor: str = None) -> str:
        """Collect command output from FTD/WLC/problematic devices with careful buffer management"""
        logger.info(f"{ip_address}: Running ({vendor or 'special'}): {command}")
        try:
            # Clear buffer thoroughly
            for _ in range(3):
                try:
                    connection.read_channel()
                except:
                    pass
                time.sleep(0.2)
            
            # Send newline to ensure clean prompt
            connection.write_channel('\n')
            time.sleep(0.5)
            prompt = connection.read_channel()
            
            # Verify we have a prompt
            if not prompt or ('>' not in prompt and '#' not in prompt and '(' not in prompt):
                logger.debug(f"{ip_address}: No prompt detected, sending another newline")
                connection.write_channel('\n')
                time.sleep(0.5)
                connection.read_channel()
            
            # Send the actual command
            connection.write_channel(command + '\n')
            time.sleep(1)  # Give device time to process
            
            # Read output with shorter timeout
            output = ""
            read_start = time.time()
            max_wait = 30  # 30 seconds max per command
            last_real_data = time.time()
            more_patterns = ['--More--', '-- More --', '<--- More --->', '--more--']
            
            while (time.time() - read_start) < max_wait:
                new_data = connection.read_channel()
                if new_data:
                    output += new_data
                    
                    # Check if this is real data (not just whitespace/echo)
                    is_real = len(new_data) > 3 or any(c.isalnum() for c in new_data)
                    if is_real:
                        last_real_data = time.time()
                    
                    # Handle --More--
                    if any(p in new_data for p in more_patterns):
                        time.sleep(0.1)
                        connection.write_channel(' ')
                        time.sleep(0.1)
                        continue
                    
                    # Check for prompt (command done) - various device prompts
                    stripped = output.rstrip()
                    if any(stripped.endswith(p) for p in ['>', '#', ')', ']']):
                        if len(output) > len(command) + 20:  # Got real output
                            break
                else:
                    time.sleep(0.2)
                    # Give up after 5 seconds of no real data
                    if (time.time() - last_real_data) > 5:
                        break
            
            # Clean output
            output = output.strip()
            for p in more_patterns:
                output = output.replace(p, '')
            output = re.sub(r'\x08+\s*\x08*', '', output)
            
            # Remove command echo if present
            lines = output.split('\n')
            if lines and command in lines[0]:
                output = '\n'.join(lines[1:])
            
            logger.info(f"{ip_address}: Got {len(output)} bytes from '{command}'")
            
            # Check for errors
            error_indicators = ['Syntax error', 'Illegal parameter', '% Invalid', 'Unknown command', 'Incorrect usage']
            if any(err in output for err in error_indicators):
                logger.warning(f"{ip_address}: Command '{command}' returned error")
                
            return output.strip()
            
        except Exception as e:
            logger.warning(f"{ip_address}: Failed to run {command}: {e}")
            return ""
    
    def _fallback_command(self, connection, ip_address: str, command: str) -> str:
        """Fallback command execution using write_channel - faster version"""
        logger.debug(f"{ip_address}: Trying fallback method for {command}")
        try:
            # Clear buffer
            connection.read_channel()
            time.sleep(0.3)
            
            # Send command
            connection.write_channel(command + '\n')
            time.sleep(1)  # Reduced from 10s
            
            output = ""
            read_start = time.time()
            last_data_time = time.time()
            
            while (time.time() - read_start) < 20:  # Reduced from 60s
                new_data = connection.read_channel()
                if new_data:
                    output += new_data
                    last_data_time = time.time()
                    
                    # Handle --More-- if present
                    if '--More--' in new_data or '-- More --' in new_data:
                        connection.write_channel(' ')
                        time.sleep(0.2)
                        continue
                    
                    # Check for prompt
                    if any(output.rstrip().endswith(p) for p in ['>', '#', ')', ']']):
                        if len(output) > len(command) + 10:
                            break
                else:
                    time.sleep(0.3)  # Reduced from 3s
                    # Give up after 5 seconds of no data
                    if (time.time() - last_data_time) > 5:
                        break
            
            # Clean up the output
            lines = output.split('\n')
            cleaned_lines = [line for line in lines if line.strip() != command]
            return '\n'.join(cleaned_lines).strip()
            
        except Exception as e:
            logger.warning(f"{ip_address}: Fallback command failed: {e}")
            return ""
    
    def _collect_show_tech(self, connection, ip_address: str, vendor: str,
                           device_info: DeviceInfo, enable_mode_success: bool) -> str:
        """Collect show tech-support output"""
        show_tech_cmd = CommandSets.SHOW_TECH.get(vendor, 'show tech-support')
        
        # Handle multi-command show-tech (like FTD)
        if isinstance(show_tech_cmd, list):
            return self._collect_multi_command_show_tech(connection, ip_address, 
                                                         show_tech_cmd, device_info)
        
        # For FTD single command, use special handling
        if vendor == 'cisco_ftd':
            return self._collect_ftd_show_tech(connection, ip_address, device_info)
        
        # For WLC, use special handling (WLC prompts can be tricky)
        if vendor in ['cisco_wlc', 'cisco_wlc_ssh']:
            return self._collect_wlc_show_tech(connection, ip_address, device_info, show_tech_cmd)
        
        # Standard show tech-support collection
        logger.info(f"{ip_address} ({device_info.hostname}): Collecting {show_tech_cmd}...")
        
        try:
            # Try terminal length 0 first (varies by vendor)
            try:
                connection.send_command("terminal length 0", read_timeout=5)
            except:
                try:
                    connection.send_command("terminal pager 0", read_timeout=5)
                except:
                    pass
            
            # Send the show tech command with paging handling
            show_tech_output = self._send_command_with_paging(
                connection, show_tech_cmd, ip_address, self.show_tech_timeout
            )
            
            return show_tech_output
            
        except Exception as e:
            logger.error(f"{ip_address}: Error collecting show tech: {e}")
            return ""
    
    def _collect_wlc_show_tech(self, connection, ip_address: str, device_info: DeviceInfo, 
                               show_tech_cmd: str) -> str:
        """Special handling for WLC show tech-support"""
        logger.info(f"{ip_address} ({device_info.hostname}): Collecting {show_tech_cmd} (WLC)...")
        
        try:
            # WLC uses 'config paging disable' to disable paging
            try:
                connection.write_channel('config paging disable\n')
                time.sleep(1)
                connection.read_channel()
            except:
                pass
            
            # Send show tech command
            connection.write_channel(show_tech_cmd + '\n')
            time.sleep(2)
            
            # Read output
            output = ""
            read_start = time.time()
            max_wait = self.show_tech_timeout
            last_data_time = time.time()
            last_size = 0
            last_log_time = time.time()
            
            while (time.time() - read_start) < max_wait:
                new_data = connection.read_channel()
                
                if new_data:
                    output += new_data
                    last_data_time = time.time()
                    
                    # Log progress
                    current_size = len(output)
                    if current_size - last_size > 50000 or (time.time() - last_log_time) > 30:
                        logger.info(f"{ip_address}: Received {current_size:,} bytes so far...")
                        last_size = current_size
                        last_log_time = time.time()
                    
                    # Handle --More-- or similar
                    if '--More--' in new_data or 'Press any key' in new_data:
                        connection.write_channel(' ')
                        time.sleep(0.2)
                        continue
                    
                    # Check for prompt (command done)
                    stripped = output.rstrip()
                    if (stripped.endswith('>') or stripped.endswith(')')) and len(output) > 5000:
                        logger.info(f"{ip_address}: WLC prompt detected, command complete")
                        break
                else:
                    time.sleep(0.5)
                    # Give up after 60 seconds of no data
                    if (time.time() - last_data_time) > 60:
                        logger.info(f"{ip_address}: No data for 60s, assuming complete")
                        break
            
            # Clean output
            output = output.replace('--More--', '').replace('--more--', '')
            output = re.sub(r'\x08+\s*\x08*', '', output)
            
            logger.info(f"{ip_address}: WLC show tech collected {len(output):,} bytes")
            return output
            
        except Exception as e:
            logger.error(f"{ip_address}: WLC show tech failed: {e}")
            return ""
    
    def _collect_multi_command_show_tech(self, connection, ip_address: str,
                                          commands: list, device_info: DeviceInfo) -> str:
        """Collect show tech from multiple commands (for FTD-like devices)"""
        output = ""
        logger.info(f"{ip_address} ({device_info.hostname}): Collecting show tech (multi-command)...")
        
        for cmd in commands:
            try:
                output += f"\n{'='*80}\n{cmd}\n{'='*80}\n"
                
                # Clear buffer
                for _ in range(3):
                    try:
                        connection.read_channel()
                    except:
                        pass
                    time.sleep(0.5)
                
                # Send command
                connection.write_channel(cmd + '\n')
                time.sleep(10)
                
                # Read output
                cmd_output = ""
                read_start = time.time()
                max_wait = 120
                consecutive_empty = 0
                
                while (time.time() - read_start) < max_wait:
                    new_data = connection.read_channel()
                    if new_data:
                        cmd_output += new_data
                        consecutive_empty = 0
                        
                        if '--More--' in new_data:
                            time.sleep(2)
                            connection.write_channel(' ')
                            time.sleep(3)
                            continue
                        
                        if cmd_output.rstrip().endswith('>') or cmd_output.rstrip().endswith('#'):
                            break
                    else:
                        consecutive_empty += 1
                        time.sleep(3)
                        if consecutive_empty >= 10:
                            break
                
                # Clean output
                cmd_output = re.sub(r'--More--\s*', '', cmd_output)
                cmd_output = re.sub(r'\x08+\s*\x08*', '', cmd_output)
                
                if 'Syntax error' in cmd_output or 'Illegal parameter' in cmd_output:
                    logger.warning(f"{ip_address}: Command '{cmd}' returned error")
                    output += f"Command error: {cmd_output.strip()}\n"
                else:
                    output += cmd_output.strip() + "\n"
                    logger.info(f"{ip_address}: Got {len(cmd_output)} bytes from {cmd}")
                    
            except Exception as e:
                output += f"ERROR: {e}\n"
                logger.warning(f"{ip_address}: Command '{cmd}' failed: {e}")
            
            time.sleep(5)
        
        return output
    
    def _collect_ftd_show_tech(self, connection, ip_address: str, device_info: DeviceInfo) -> str:
        """Special handling for FTD show tech-support"""
        logger.info(f"{ip_address} ({device_info.hostname}): Collecting show tech-support (FTD)...")
        logger.info(f"{ip_address}: FTD mode - pager requires spaces to continue...")
        
        try:
            # Step 1: CRITICAL - Get to a clean prompt state
            logger.info(f"{ip_address}: Resetting FTD session to clean state...")
            
            # Clear any pending data
            for _ in range(5):
                try:
                    connection.read_channel()
                except:
                    pass
                time.sleep(0.2)
            
            # Send Ctrl+C to cancel any stuck command, then newline
            connection.write_channel('\x03')  # Ctrl+C
            time.sleep(1)
            connection.read_channel()
            
            # Send newline and wait for prompt
            connection.write_channel('\n')
            time.sleep(2)
            prompt_check = connection.read_channel()
            
            # Verify we got a proper FTD prompt
            if prompt_check and ('>' in prompt_check or '#' in prompt_check):
                logger.info(f"{ip_address}: FTD session ready (got prompt: {prompt_check.strip()[-30:]})")
            else:
                # Try once more
                connection.write_channel('\n')
                time.sleep(2)
                prompt_check = connection.read_channel()
                if prompt_check and ('>' in prompt_check or '#' in prompt_check):
                    logger.info(f"{ip_address}: FTD session ready on retry")
                else:
                    logger.warning(f"{ip_address}: Could not verify FTD prompt, attempting anyway...")
            
            # Step 2: Send the show tech-support command
            logger.info(f"{ip_address}: Sending 'show tech-support' command...")
            connection.write_channel('show tech-support\n')
            
            # Step 3: Wait for REAL output to start (not just command echo)
            # FTD show tech starts with headers like "Cisco Firepower" or "==============="
            logger.info(f"{ip_address}: Waiting for FTD show tech output to begin...")
            
            initial_output = ""
            wait_start = time.time()
            real_output_started = False
            
            while (time.time() - wait_start) < 60:  # Wait up to 60s for output to start
                time.sleep(1)
                chunk = connection.read_channel()
                if chunk:
                    initial_output += chunk
                    # Check for signs of real show tech output (not just echo or prompt)
                    if len(initial_output) > 100 or any(x in initial_output for x in 
                        ['Cisco', 'Firepower', '====', '----', 'Version', 'Serial', 'show tech']):
                        real_output_started = True
                        logger.info(f"{ip_address}: Real output detected ({len(initial_output)} bytes)")
                        break
                    # Check for --More-- which means output has started
                    if '--More--' in initial_output:
                        real_output_started = True
                        logger.info(f"{ip_address}: Pager detected, output started")
                        break
            
            if not real_output_started:
                logger.error(f"{ip_address}: FTD show tech did not produce output after 60s")
                logger.debug(f"{ip_address}: Initial output was: {initial_output[:200]}")
                return initial_output
            
            # Step 4: Read output with proper paging
            show_tech_output = initial_output
            read_start = time.time()
            max_wait = self.show_tech_timeout
            pages_handled = 0
            last_size = len(show_tech_output)
            last_log_time = time.time()
            last_real_data_time = time.time()
            
            # Track consecutive small reads (likely just space echoes)
            small_read_count = 0
            
            logger.info(f"{ip_address}: Reading FTD output (will send spaces for --More--)...")
            
            while (time.time() - read_start) < max_wait:
                new_data = connection.read_channel()
                
                if new_data:
                    data_len = len(new_data)
                    show_tech_output += new_data
                    
                    # Detect if this is real data or just space echo
                    is_real_data = data_len > 5 or any(c.isalpha() for c in new_data if c != ' ')
                    
                    if is_real_data:
                        small_read_count = 0
                        last_real_data_time = time.time()
                    else:
                        small_read_count += 1
                    
                    # Log progress every 30 seconds or every 50KB
                    current_size = len(show_tech_output)
                    if current_size - last_size > 50000 or (time.time() - last_log_time) > 30:
                        logger.info(f"{ip_address}: Received {current_size:,} bytes, {pages_handled} --More-- pages...")
                        last_size = current_size
                        last_log_time = time.time()
                    
                    # Check for --More-- prompts
                    if '--More--' in new_data or '-- More --' in new_data:
                        pages_handled += 1
                        time.sleep(0.1)
                        connection.write_channel(' ')
                        time.sleep(0.1)
                        continue
                    
                    # Check for prompt (command done)
                    stripped = show_tech_output.rstrip()
                    if (stripped.endswith('>') or stripped.endswith('#')) and len(show_tech_output) > 5000:
                        logger.info(f"{ip_address}: FTD prompt detected, command complete ({len(show_tech_output):,} bytes)")
                        break
                        
                else:
                    # No data - might be stuck on --More-- we didn't see
                    time.sleep(0.5)
                    
                    # Only send proactive space if we've been getting real data recently
                    # and haven't received anything for 3 seconds
                    time_since_real_data = time.time() - last_real_data_time
                    if time_since_real_data > 3 and time_since_real_data < 30:
                        connection.write_channel(' ')
                        time.sleep(0.3)
                    
                    # If no real data for 90 seconds, give up
                    if time_since_real_data > 90:
                        logger.info(f"{ip_address}: No real data for 90s, assuming complete")
                        break
                
                # Safety: if we're just getting space echoes for too long, something is wrong
                if small_read_count > 50:
                    logger.warning(f"{ip_address}: Too many small reads (space echoes?), checking session...")
                    connection.write_channel('\n')
                    time.sleep(2)
                    check = connection.read_channel()
                    if '>' in check or '#' in check:
                        logger.info(f"{ip_address}: Got prompt - command may have finished")
                        show_tech_output += check
                        break
                    small_read_count = 0
            
            logger.info(f"{ip_address}: FTD collection complete: {len(show_tech_output):,} bytes, {pages_handled} pages")
            
            # Clean output
            show_tech_output = show_tech_output.replace('--More--', '')
            show_tech_output = show_tech_output.replace('-- More --', '')
            show_tech_output = re.sub(r'\x08+\s*\x08*', '', show_tech_output)
            show_tech_output = re.sub(r' +\n', '\n', show_tech_output)
            
            return show_tech_output
            
        except Exception as e:
            logger.error(f"{ip_address}: FTD show tech failed: {e}")
            import traceback
            logger.debug(traceback.format_exc())
            return ""
    
    def _parse_show_tech_for_device_info(self, show_tech_output: str, device_info: DeviceInfo, vendor: str):
        """Parse show-tech output to fill in any missing device information"""
        
        # Normalize line endings
        output = show_tech_output.replace('\r\n', '\n').replace('\r', '\n')
        
        # Hostname - search entire output (running-config often at end)
        if not device_info.hostname or device_info.hostname in ('Unknown', ''):
            hostname_match = re.search(r'^hostname[ \t]+(\S+)', output, re.MULTILINE)
            if hostname_match:
                device_info.hostname = hostname_match.group(1)
                logger.info(f"{device_info.ip_address}: Parsed hostname from show-tech: {device_info.hostname}")
        
        # Serial Number
        if not device_info.serial_number or device_info.serial_number in ('Unknown', ''):
            # FTD format: ": Serial Number: XXXXXXX"
            serial_match = re.search(r':\s*Serial\s*Number:\s*(\S+)', output, re.IGNORECASE)
            if not serial_match:
                # Cisco IOS format: "Processor board ID XXXXXXX"
                serial_match = re.search(r'Processor board ID\s+(\S+)', output)
            if not serial_match:
                # Generic format
                serial_match = re.search(r'[Ss]erial\s*[Nn]umber\s*[:\s]+([A-Z0-9]{9,})', output)
            if serial_match:
                device_info.serial_number = serial_match.group(1)
                logger.info(f"{device_info.ip_address}: Parsed serial from show-tech: {device_info.serial_number}")
        
        # Model
        if not device_info.model or device_info.model in ('Unknown', ''):
            # FTD format: ": Hardware:   FPR-1140, ..."
            model_match = re.search(r':\s*Hardware:\s*(FPR-\d+|Firepower[- ]\d+)', output, re.IGNORECASE)
            if not model_match:
                # Cisco IOS format: "cisco WS-C3850-48P"
                model_match = re.search(r'cisco\s+([\w-]+)\s+(?:\(|processor|revision)', output, re.IGNORECASE)
            if not model_match:
                # PID format from show inventory
                model_match = re.search(r'PID:\s*(\S+)', output)
            if model_match:
                device_info.model = model_match.group(1).strip()
                logger.info(f"{device_info.ip_address}: Parsed model from show-tech: {device_info.model}")
        
        # Firmware Version
        if not device_info.firmware_version or device_info.firmware_version in ('Unknown', ''):
            # FTD format: "NGFW Version 7.6.0"
            version_match = re.search(r'NGFW\s+Version\s+([\d\.]+)', output, re.IGNORECASE)
            if not version_match:
                # Cisco IOS format: "Version 17.3.4a"
                version_match = re.search(r'[Vv]ersion\s+([\d\.]+[a-zA-Z]?)', output)
            if version_match:
                device_info.firmware_version = version_match.group(1)
                logger.info(f"{device_info.ip_address}: Parsed firmware from show-tech: {device_info.firmware_version}")
        
        # Uptime - FTD shows in show version section
        if not device_info.uptime or device_info.uptime in ('Unknown', '', 'N/A'):
            # FTD: "up 14 days 3 hours"
            uptime_match = re.search(r'[Uu]p\s+(\d+\s*days?,?\s*\d+\s*hours?)', output)
            if not uptime_match:
                # Cisco IOS: "uptime is 14 days, 3 hours, 22 minutes"
                uptime_match = re.search(r'uptime is\s+(.+?)(?:\n|$)', output, re.IGNORECASE)
            if not uptime_match:
                uptime_match = re.search(r'[Uu]ptime[:\s]+(.+?)(?:\n|$)', output)
            if uptime_match:
                device_info.uptime = uptime_match.group(1).strip()
                logger.info(f"{device_info.ip_address}: Parsed uptime from show-tech: {device_info.uptime}")
        
        # CPU Usage - FTD show cpu output
        if not device_info.cpu_usage or device_info.cpu_usage in ('Unknown', '', 'N/A'):
            # FTD: "CPU 5 min utilization: 10%"
            cpu_match = re.search(r'CPU\s+(?:5\s*min\s+)?[Uu]tilization[:\s]+(\d+(?:\.\d+)?)\s*%', output)
            if not cpu_match:
                # Generic: "10% CPU"
                cpu_match = re.search(r'(\d+(?:\.\d+)?)\s*%\s*(?:CPU|cpu)', output)
            if not cpu_match:
                # FTD alternate: "Current CPU utilization: 10%"
                cpu_match = re.search(r'[Cc]urrent\s+CPU\s+[Uu]tilization[:\s]+(\d+(?:\.\d+)?)', output)
            if cpu_match:
                device_info.cpu_usage = f"{cpu_match.group(1)}%"
                logger.info(f"{device_info.ip_address}: Parsed CPU from show-tech: {device_info.cpu_usage}")
        
        # Memory - FTD show memory output
        if not device_info.memory_total or device_info.memory_total in ('Unknown', '', 'N/A'):
            # FTD: "Total memory:       5114671713 bytes (100%)"
            total_match = re.search(r'Total\s+memory:\s*([\d,]+)\s*bytes', output, re.IGNORECASE)
            if total_match:
                total_bytes = int(total_match.group(1).replace(',', ''))
                total_gb = round(total_bytes / (1024**3), 1)
                device_info.memory_total = f"{total_gb} GB"
                logger.info(f"{device_info.ip_address}: Parsed memory total from show-tech: {device_info.memory_total}")
        
        if not device_info.memory_used or device_info.memory_used in ('Unknown', '', 'N/A'):
            # FTD: "Used memory:        3090903144 bytes (60%)"
            used_match = re.search(r'Used\s+memory:\s*([\d,]+)\s*bytes\s*\((\d+)%\)', output, re.IGNORECASE)
            if used_match:
                used_bytes = int(used_match.group(1).replace(',', ''))
                used_gb = round(used_bytes / (1024**3), 1)
                used_percent = used_match.group(2)
                device_info.memory_used = f"{used_gb} GB"
                device_info.memory_percent = f"{used_percent}%"
                logger.info(f"{device_info.ip_address}: Parsed memory used from show-tech: {device_info.memory_used} ({device_info.memory_percent})")
            else:
                # Try free memory to calculate used
                free_match = re.search(r'Free\s+memory:\s*([\d,]+)\s*bytes\s*\((\d+)%\)', output, re.IGNORECASE)
                if free_match:
                    free_percent = int(free_match.group(2))
                    used_percent = 100 - free_percent
                    device_info.memory_percent = f"{used_percent}%"
                    logger.info(f"{device_info.ip_address}: Parsed memory percent from show-tech: {device_info.memory_percent}")

    def _save_show_tech(self, ip_address: str, hostname: str, category: str,
                        show_tech_output: str) -> Path:
        """Save show-tech output to file"""
        # Create safe filename
        safe_hostname = re.sub(r'[<>:"/\\|?*]', '_', hostname)
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        
        category_folder = self.output_dir / category
        category_folder.mkdir(exist_ok=True)
        
        filename = f"{safe_hostname}_show-tech_{timestamp}.txt"
        filepath = category_folder / filename
        
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(f"Device: {hostname}\n")
            f.write(f"IP Address: {ip_address}\n")
            f.write(f"Category: {category}\n")
            f.write(f"Collection Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write("=" * 80 + "\n\n")
            f.write(show_tech_output)
        
        return filepath
    
    def connect_and_collect(self, ip_address: str) -> DeviceInfo:
        """Connect to device, detect vendor, collect inventory and show-tech"""
        device_info = DeviceInfo(ip_address=ip_address)
        device_info.collection_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        # Check if this IP is already being processed
        if not self.session_tracker.acquire(ip_address):
            logger.warning(f"{ip_address}: Already has an active session, skipping")
            device_info.status = "Skipped"
            device_info.error_message = "Duplicate session prevented"
            return device_info
        
        connection = None
        try:
            logger.info(f"Connecting to {ip_address}...")
            
            successful_credential = None
            device_reachable = False
            detected_type = None
            connection_method = None
            successful_secret = None
            
            # Try each username/password combination until one works
            auth_errors = []
            cred_index = 0
            
            for username, passwords, secret in self.credentials:
                for password in passwords:
                    cred_index += 1
                    try:
                        connection, detected_type, connection_method, error = self._try_connection(
                            ip_address, username, password, cred_index, secret
                        )
                        
                        if connection is not None:
                            device_reachable = True
                            successful_credential = (username, cred_index)
                            successful_secret = secret
                            logger.info(f"{ip_address}: Login successful with credential {cred_index}/{self.total_combinations} (user: {username}) via {connection_method}")
                            break
                        else:
                            if error and 'timeout' in error.lower():
                                # Device unreachable
                                self.tried_ip_manager.mark_unreachable(ip_address, "timeout")
                                device_info.reachable = "No"
                                device_info.login_status = "N/A"
                                device_info.config_pull_status = "N/A"
                                device_info.show_tech_status = "N/A"
                                device_info.status = "Failed"
                                device_info.error_message = "Connection timeout - device unreachable"
                                logger.error(f"{ip_address}: Connection timeout - device unreachable")
                                return device_info
                            
                    except NetmikoAuthenticationException as e:
                        device_reachable = True
                        auth_errors.append(f"Cred {cred_index} ({username}): Auth failed")
                        logger.debug(f"{ip_address}: Credential {cred_index}/{self.total_combinations} ({username}) failed authentication")
                        if connection:
                            try:
                                connection.disconnect()
                            except:
                                pass
                            connection = None
                        continue
                    except Exception as e:
                        auth_errors.append(f"Cred {cred_index} ({username}): {str(e)[:50]}")
                        logger.debug(f"{ip_address}: Credential {cred_index} failed: {e}")
                        if connection:
                            try:
                                connection.disconnect()
                            except:
                                pass
                            connection = None
                        continue
                
                if connection is not None:
                    break
            
            # If no connection was established
            if connection is None:
                device_info.reachable = "Yes" if device_reachable else "No"
                device_info.login_status = "Auth Failed" if device_reachable else "Failed"
                device_info.config_pull_status = "N/A"
                device_info.show_tech_status = "N/A"
                device_info.status = "Failed"
                device_info.error_message = "; ".join(auth_errors) if auth_errors else "Connection failed"
                if not device_reachable:
                    self.tried_ip_manager.mark_unreachable(ip_address, "connection_failed")
                logger.error(f"{ip_address}: All credentials failed")
                return device_info
            
            # Connection successful
            device_info.reachable = "Yes"
            device_info.login_status = "Success"
            device_info.connection_method = connection_method
            
            # Probe for vendor if autodetect didn't work well
            vendor, probe_output = VendorDetector.probe_device(connection, ip_address)
            
            # If probe didn't detect vendor, try additional detection from output
            if not vendor and probe_output:
                vendor = VendorDetector.detect_from_output(probe_output)
                if vendor:
                    logger.info(f"{ip_address}: Fallback detected vendor as {vendor}")
            
            # If still no vendor, default to cisco_ios
            if not vendor:
                vendor = 'cisco_ios'
                logger.warning(f"{ip_address}: Could not detect vendor, defaulting to cisco_ios")
            
            device_info.vendor = vendor
            
            # Map to Netmiko device type
            netmiko_type = CommandSets.NETMIKO_DEVICE_TYPES.get(vendor, 'cisco_ios')
            
            # Handle enable mode
            enable_mode_success = self._handle_enable_mode(connection, ip_address, vendor,
                                                            successful_secret, device_info)
            
            # Collect inventory
            outputs, cmd_succeeded, cmd_failed = self._collect_inventory(
                connection, ip_address, vendor, probe_output, device_info
            )
            
            # Parse the outputs
            parsed_info = OutputParser.parse(vendor, outputs)
            
            # Update device_info with parsed data
            if parsed_info.get('hostname'):
                device_info.hostname = parsed_info['hostname']
            if parsed_info.get('model'):
                device_info.model = parsed_info['model']
            if parsed_info.get('serial_number'):
                device_info.serial_number = parsed_info['serial_number']
            if parsed_info.get('firmware_version'):
                device_info.firmware_version = parsed_info['firmware_version']
            if parsed_info.get('uptime'):
                device_info.uptime = parsed_info['uptime']
            if parsed_info.get('cpu_usage'):
                device_info.cpu_usage = parsed_info['cpu_usage']
            if parsed_info.get('memory_total'):
                device_info.memory_total = parsed_info['memory_total']
            if parsed_info.get('memory_used'):
                device_info.memory_used = parsed_info['memory_used']
            if parsed_info.get('memory_percent'):
                device_info.memory_percent = parsed_info['memory_percent']
            
            # Determine config pull status
            if cmd_succeeded > 0 and cmd_failed == 0:
                device_info.config_pull_status = "Success"
            elif cmd_succeeded > 0:
                device_info.config_pull_status = "Partial"
            else:
                device_info.config_pull_status = "Failed"
            
            # Categorize device
            device_info.device_category = DeviceCategorizer.categorize(
                device_info.model, outputs.get('version', ''), vendor, device_info.hostname
            )
            
            # If device is categorized as Firewall but vendor wasn't detected as firewall type,
            # try to re-detect from output for proper show-tech handling
            if device_info.device_category == 'Firewall' and vendor not in ['cisco_asa', 'cisco_ftd', 'paloalto_panos', 'fortinet']:
                version_text = outputs.get('version', '') + ' ' + outputs.get('managers', '')
                if any(x in version_text for x in ['Firepower', 'FTD', 'Threat Defense']):
                    vendor = 'cisco_ftd'
                    device_info.vendor = vendor
                    logger.info(f"{ip_address}: Re-detected as FTD based on Firewall category and output")
                elif any(x in version_text for x in ['ASA', 'Adaptive Security']):
                    vendor = 'cisco_asa'
                    device_info.vendor = vendor
                    logger.info(f"{ip_address}: Re-detected as ASA based on Firewall category and output")
            
            # Collect show tech-support
            show_tech_output = self._collect_show_tech(connection, ip_address, vendor,
                                                        device_info, enable_mode_success)
            
            # Save show-tech if we got meaningful output
            if show_tech_output and len(show_tech_output) > 500:
                # Parse show-tech to fill in any missing device info
                self._parse_show_tech_for_device_info(show_tech_output, device_info, vendor)
                
                # Re-categorize if we now have better info
                if device_info.hostname == 'Unknown' or device_info.device_category == 'Uncategorized':
                    device_info.device_category = DeviceCategorizer.categorize(
                        device_info.model, show_tech_output[:5000], vendor, device_info.hostname
                    )
                
                filepath = self._save_show_tech(ip_address, device_info.hostname,
                                                device_info.device_category, show_tech_output)
                device_info.show_tech_status = "Success"
                device_info.show_tech_file = str(filepath)
                logger.info(f"{ip_address}: Show tech saved to {filepath}")
            else:
                device_info.show_tech_status = "Failed"
                if not enable_mode_success:
                    device_info.error_message += "Show tech failed (enable mode failed); "
                else:
                    device_info.error_message += "Show tech output empty or too short; "
            
            # Determine overall status
            if device_info.config_pull_status == "Success" and device_info.show_tech_status == "Success":
                device_info.status = "Success"
            elif device_info.config_pull_status == "Failed" and device_info.show_tech_status == "Failed":
                device_info.status = "Failed"
            else:
                device_info.status = "Partial"
            
            logger.info(f"{ip_address} ({device_info.hostname}): Collection complete - "
                       f"Login: {device_info.login_status}, Enable: {device_info.enable_status}, "
                       f"Config: {device_info.config_pull_status}, ShowTech: {device_info.show_tech_status}")
            
        except Exception as e:
            if device_info.login_status == "Success":
                if device_info.config_pull_status == "Pending":
                    device_info.config_pull_status = "Failed"
                if device_info.show_tech_status == "Pending":
                    device_info.show_tech_status = "Failed"
                device_info.status = "Partial"
                device_info.error_message += f"Error after login: {e}"
                logger.error(f"{ip_address}: Logged in but error occurred: {e}")
            else:
                device_info.login_status = "Failed"
                device_info.config_pull_status = "N/A"
                device_info.show_tech_status = "N/A"
                device_info.status = "Failed"
                device_info.error_message = str(e)
                logger.error(f"{ip_address}: Error - {e}")
        
        finally:
            if connection:
                try:
                    connection.disconnect()
                except:
                    pass
            self.session_tracker.release(ip_address)
        
        return device_info
    
    def collect_all(self, ip_addresses: list, inventory_file: str = None) -> list:
        """
        Collect from multiple devices using thread pool.
        
        Features:
        - Filters out previously tried unreachable IPs (from tried_ip.log)
        - Ensures no duplicate IPs are processed
        - Limits concurrent connections to max_workers (default 5)
        - Prevents multiple sessions to the same IP
        - Saves inventory to Excel after EACH device completes (if inventory_file provided)
        """
        results = []
        results_lock = threading.Lock()
        
        # Remove duplicates while preserving order
        seen = set()
        unique_ips = []
        for ip in ip_addresses:
            if ip not in seen:
                seen.add(ip)
                unique_ips.append(ip)
        
        if len(unique_ips) < len(ip_addresses):
            duplicates_removed = len(ip_addresses) - len(unique_ips)
            logger.info(f"Removed {duplicates_removed} duplicate IP(s) from input list")
        
        # Filter out previously tried unreachable IPs
        ips_to_process = self.tried_ip_manager.filter_untried(unique_ips)
        
        # Create "skipped" results for the filtered IPs
        skipped_ips = set(unique_ips) - set(ips_to_process)
        for ip in skipped_ips:
            results.append(DeviceInfo(
                ip_address=ip,
                status="Skipped",
                reachable="No",
                login_status="N/A",
                config_pull_status="N/A",
                show_tech_status="N/A",
                error_message="Previously tried - unreachable (see tried_ip.log)",
                collection_time=datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            ))
        
        if not ips_to_process:
            logger.warning("No IPs to process after filtering")
            return results
        
        logger.info(f"Processing {len(ips_to_process)} IP(s) with {self.max_workers} concurrent workers")
        
        # Track progress
        completed_count = [0]
        total_count = len(ips_to_process)
        
        def save_progress(result):
            """Save inventory after each device completes"""
            with results_lock:
                results.append(result)
                completed_count[0] += 1
                
                # Log progress
                percent = (completed_count[0] / total_count) * 100
                status_emoji = "✓" if result.status == "Success" else ("◐" if result.status == "Partial" else "✗")
                print(f"  [{completed_count[0]:3d}/{total_count}] {status_emoji} {result.ip_address:15s} "
                      f"[{result.device_category:12s}] {result.hostname[:20]:20s} "
                      f"Login:{result.login_status:8s} Config:{result.config_pull_status:8s} ShowTech:{result.show_tech_status}")
                
                # Save to Excel after each device
                if inventory_file:
                    try:
                        ExcelHandler.write_inventory(results.copy(), inventory_file)
                    except Exception as e:
                        logger.warning(f"Could not save interim inventory: {e}")
        
        # Process with thread pool
        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            futures = {executor.submit(self.connect_and_collect, ip): ip for ip in ips_to_process}
            
            for future in as_completed(futures):
                ip = futures[future]
                try:
                    result = future.result()
                    save_progress(result)
                except Exception as e:
                    logger.error(f"{ip}: Thread exception - {e}")
                    result = DeviceInfo(
                        ip_address=ip,
                        status="Failed",
                        error_message=f"Thread exception: {e}",
                        collection_time=datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    )
                    save_progress(result)
        
        return results
