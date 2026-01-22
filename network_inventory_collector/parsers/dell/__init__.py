"""
Dell OS9 and OS10 device output parsers.
"""

from .os10_parser import parse_dell_os10
from .os9_parser import parse_dell_os9

__all__ = ['parse_dell_os10', 'parse_dell_os9']
