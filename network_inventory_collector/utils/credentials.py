"""
Credential handling for SSH/Telnet and API authentication.
"""

import logging
from typing import Dict, List, Tuple, Optional

logger = logging.getLogger(__name__)


def read_credentials(filepath: str) -> List[Tuple[str, List[str], Optional[str]]]:
    """
    Read credentials from file - supports multiple usernames, each with multiple passwords,
    and optional enable/secret passwords.
    
    Returns list of tuples: [(username1, [passwords], secret), (username2, [passwords], secret), ...]
    
    File format:
        username=admin
        password=pass1
        password=pass2
        secret=enablepass    # Optional - enable/secret password
        
        username=readonly
        password=pass3
        password=pass4
        # No secret = will try password as enable password
    
    The 'secret' is the enable password for privileged mode. If not specified,
    the script will try using the login password as the enable password.
    """
    try:
        with open(filepath, 'r') as f:
            lines = f.readlines()
        
        credentials = []  # List of (username, [passwords], secret) tuples
        current_username = None
        current_passwords = []
        current_secret = None
        
        for line in lines:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            
            if '=' in line:
                key, value = line.split('=', 1)
                key = key.strip().lower()
                value = value.strip()
                
                if key in ['username', 'user']:
                    # Save previous username/passwords if exists
                    if current_username and current_passwords:
                        credentials.append((current_username, current_passwords, current_secret))
                    # Start new username
                    current_username = value
                    current_passwords = []
                    current_secret = None
                elif key in ['password', 'pass']:
                    if value and value not in current_passwords:
                        current_passwords.append(value)
                elif key in ['secret', 'enable', 'enable_password', 'enablepass']:
                    current_secret = value
            elif ':' in line and not current_username:
                # Legacy format: username:password (only if no username set yet)
                parts = line.split(':', 1)
                if len(parts) == 2:
                    current_username = parts[0].strip()
                    if parts[1].strip():
                        current_passwords.append(parts[1].strip())
        
        # Don't forget the last username/passwords
        if current_username and current_passwords:
            credentials.append((current_username, current_passwords, current_secret))
        
        if not credentials:
            raise ValueError("Could not find any valid username/password combinations in credentials file")
        
        # Calculate total combinations for logging
        total_combinations = sum(len(passwords) for _, passwords, _ in credentials)
        secrets_count = sum(1 for _, _, secret in credentials if secret)
        logger.info(f"Loaded {len(credentials)} username(s) with {total_combinations} total credential combinations")
        if secrets_count > 0:
            logger.info(f"  {secrets_count} username(s) have explicit enable/secret passwords")
        
        return credentials
        
    except Exception as e:
        logger.error(f"Error reading credentials file: {e}")
        raise


class APICredentialReader:
    """Read API credentials from configuration file"""
    
    @staticmethod
    def read_api_credentials(filepath: str) -> Dict[str, Dict[str, str]]:
        """
        Read API credentials from file.
        
        Expected format:
        [catalyst_center]
        host=dnac.example.com
        username=admin
        password=secret
        
        [meraki]
        api_key=your-meraki-api-key
        org_id=123456789012345678
        
        [mist]
        api_token=your-mist-token
        region=global
        org_id=optional-org-id
        
        Returns dict with platform configs.
        """
        credentials = {}
        current_section = None
        
        try:
            with open(filepath, 'r') as f:
                for line in f:
                    line = line.strip()
                    
                    # Skip empty lines and comments
                    if not line or line.startswith('#'):
                        continue
                    
                    # Check for section header
                    if line.startswith('[') and line.endswith(']'):
                        current_section = line[1:-1].lower()
                        credentials[current_section] = {}
                        continue
                    
                    # Parse key=value
                    if '=' in line and current_section:
                        key, value = line.split('=', 1)
                        key = key.strip()
                        value = value.strip()
                        
                        # Strip inline comments (anything after # with space before it)
                        if '  #' in value:
                            value = value.split('  #')[0].strip()
                        elif ' #' in value:
                            value = value.split(' #')[0].strip()
                        
                        credentials[current_section][key] = value
                        logger.debug(f"API credentials: [{current_section}] {key}={value[:20]}{'...' if len(value) > 20 else ''}")
            
            # Log what was loaded
            for section, config in credentials.items():
                keys = list(config.keys())
                logger.info(f"Loaded API credentials for {section}: {', '.join(keys)}")
            
            return credentials
            
        except FileNotFoundError:
            logger.debug(f"API credentials file not found: {filepath}")
            return {}
        except Exception as e:
            logger.error(f"Error reading API credentials: {e}")
            return {}
