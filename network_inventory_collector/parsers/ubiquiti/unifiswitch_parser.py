"""
Ubiquiti UniFi Switch output parser.
UniFi switches use similar CLI to EdgeSwitch.
"""

from .edgeswitch_parser import parse_ubiquiti_edgeswitch


def parse_ubiquiti_unifiswitch(outputs: dict) -> dict:
    """
    Parse Ubiquiti UniFi Switch output - similar to EdgeSwitch.
    
    UniFi switches use similar CLI to EdgeSwitch, so we reuse that parser.
    
    Args:
        outputs: Dictionary containing command outputs
        
    Returns:
        Dictionary with parsed device information
    """
    return parse_ubiquiti_edgeswitch(outputs)
