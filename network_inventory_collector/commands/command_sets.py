"""
Command sets for different network device vendors.
Contains show-tech equivalents, inventory commands, and Netmiko device type mappings.
"""


class CommandSets:
    """Command sets for different vendors"""
    
    # Show tech equivalent commands
    # For devices without show tech-support, we can use 'SKIP' to skip show tech collection
    SHOW_TECH = {
        'cisco_ios': 'show tech-support',
        'cisco_nxos': 'show tech-support',
        'cisco_asa': 'show tech-support',
        'cisco_ftd': 'show tech-support',  # FTD CLISH supports show tech-support
        'cisco_wlc': 'show tech-support',
        'cisco_wlc_ssh': 'show tech-support',
        'arista_eos': 'show tech-support',
        'juniper_junos': 'request support information',
        'hp_procurve': 'show tech all',
        'paloalto_panos': 'show system info',  # PAN doesn't have show tech
        'fortinet': 'diagnose debug report',
        'dell_os10': 'show tech-support',
        'dell_os9': 'show tech-support',
        'ruckus_fastiron': 'show tech-support',
        'extreme_exos': 'show tech-support all',
        'ubiquiti_edgeswitch': 'show tech-support',
        'ubiquiti_edgerouter': 'show tech-support',
        'ubiquiti_unifiswitch': 'show tech-support',
        'ubiquiti_unifi_ap': 'info',  # UniFi APs use 'info' command (Linux-based)
        'unknown': 'show tech-support',  # Default to Cisco
    }
    
    # Commands to gather inventory information
    INVENTORY_COMMANDS = {
        'cisco_ios': {
            'version': 'show version',
            'inventory': 'show inventory',
            'cpu': 'show processes cpu sorted | include CPU',
            'memory': 'show memory statistics',
            'hostname': 'show running-config | include hostname',
        },
        'cisco_nxos': {
            'version': 'show version',
            'inventory': 'show inventory',
            'cpu': 'show system resources',
            'memory': 'show system resources',
            'hostname': 'show hostname',
        },
        'cisco_asa': {
            'version': 'show version',
            'inventory': 'show inventory',
            'cpu': 'show cpu usage',
            'memory': 'show memory',
            'hostname': 'show hostname',
        },
        'cisco_ftd': {
            'version': 'show version',
            'managers': 'show managers',
            # Note: hostname, serial, model parsed from show tech-support output
        },
        'cisco_wlc': {
            'version': 'show sysinfo',
            'inventory': 'show inventory',
            'cpu': 'show cpu',
            'memory': 'show memory statistics',
            'hostname': 'show sysinfo',
        },
        'cisco_wlc_ssh': {
            'version': 'show sysinfo',
            'inventory': 'show inventory',
            'cpu': 'show cpu',
            'memory': 'show memory statistics',
            'hostname': 'show sysinfo',
        },
        'arista_eos': {
            'version': 'show version',
            'inventory': 'show inventory',
            'cpu': 'show processes top once',
            'memory': 'show version',
            'hostname': 'show hostname',
        },
        'juniper_junos': {
            'version': 'show version',
            'inventory': 'show chassis hardware',
            'cpu': 'show chassis routing-engine',
            'memory': 'show chassis routing-engine',
            'hostname': 'show configuration system host-name',
        },
        'hp_procurve': {
            'version': 'show version',
            'inventory': 'show system',
            'cpu': 'show cpu',
            'memory': 'show memory',
            'hostname': 'show system',
        },
        'paloalto_panos': {
            'version': 'show system info',
            'inventory': 'show system info',
            'cpu': 'show system resources',
            'memory': 'show system resources',
            'hostname': 'show system info',
        },
        'fortinet': {
            'version': 'get system status',
            'inventory': 'get system status',
            'cpu': 'get system performance status',
            'memory': 'get system performance status',
            'hostname': 'get system status',
        },
        'dell_os10': {
            'version': 'show version',
            'inventory': 'show inventory',
            'cpu': 'show processes cpu',
            'memory': 'show processes memory',
            'hostname': 'show running-configuration | grep hostname',
        },
        'dell_os9': {
            'version': 'show version',
            'inventory': 'show inventory',
            'cpu': 'show processes cpu summary',
            'memory': 'show memory',
            'hostname': 'show running-config | grep hostname',
        },
        'ruckus_fastiron': {
            'version': 'show version',
            'inventory': 'show version',
            'cpu': 'show cpu',
            'memory': 'show memory',
            'hostname': 'show running-config | include hostname',
        },
        'extreme_exos': {
            'version': 'show version',
            'inventory': 'show switch',
            'cpu': 'show cpu-monitoring',
            'memory': 'show memory',
            'hostname': 'show switch',
        },
        'ubiquiti_edgeswitch': {
            'version': 'show version',
            'inventory': 'show hardware',
            'cpu': 'show process cpu',
            'memory': 'show process memory',
            'hostname': 'show sysinfo',
        },
        'ubiquiti_edgerouter': {
            'version': 'show version',
            'inventory': 'show hardware',
            'cpu': 'show system cpu',
            'memory': 'show system memory',
            'hostname': 'show host name',
        },
        'ubiquiti_unifiswitch': {
            'version': 'show version',
            'inventory': 'show hardware',
            'cpu': 'show process cpu',
            'memory': 'show process memory',
            'hostname': 'show sysinfo',
        },
        'ubiquiti_unifi_ap': {
            'version': 'info',
            'inventory': 'cat /etc/board.info',
            'cpu': 'ubnt-systool cpuload',
            'memory': 'cat /proc/meminfo',
            'hostname': 'info',
        },
    }
    
    # Netmiko device type mapping
    NETMIKO_DEVICE_TYPES = {
        'cisco_ios': 'cisco_ios',
        'cisco_nxos': 'cisco_nxos',
        'cisco_asa': 'cisco_asa',
        'cisco_ftd': 'cisco_ftd_ssh',
        'cisco_wlc': 'cisco_wlc',
        'cisco_wlc_ssh': 'cisco_wlc_ssh',
        'arista_eos': 'arista_eos',
        'juniper_junos': 'juniper_junos',
        'hp_procurve': 'hp_procurve',
        'paloalto_panos': 'paloalto_panos',
        'fortinet': 'fortinet',
        'dell_os10': 'dell_os10',
        'dell_os9': 'dell_force10',
        'ruckus_fastiron': 'ruckus_fastiron',
        'extreme_exos': 'extreme_exos',
        'ubiquiti_edgeswitch': 'ubiquiti_edgeswitch',
        'ubiquiti_edgerouter': 'ubiquiti_edgerouter',
        'ubiquiti_unifiswitch': 'ubiquiti_unifiswitch',
        'ubiquiti_unifi_ap': 'linux',  # UniFi APs run Linux-based OS
        'unknown': 'autodetect',
    }
    
    # Telnet device type mapping
    TELNET_DEVICE_TYPES = {
        'cisco_ios': 'cisco_ios_telnet',
        'cisco_nxos': 'cisco_nxos',  # NX-OS telnet uses same driver
        'cisco_asa': 'cisco_asa',
        'cisco_ftd': 'cisco_ftd_ssh',  # FTD doesn't typically support telnet
        'cisco_wlc': 'cisco_wlc',
        'arista_eos': 'arista_eos_telnet',
        'juniper_junos': 'juniper_junos_telnet',
        'hp_procurve': 'hp_procurve_telnet',
        'dell_os10': 'dell_os10',  # Dell OS10 telnet uses same driver
        'dell_os9': 'dell_force10',  # Dell OS9 telnet uses same driver
        'ruckus_fastiron': 'ruckus_fastiron_telnet',
        'extreme_exos': 'extreme_exos_telnet',
        'ubiquiti_edgeswitch': 'ubiquiti_edgeswitch',  # No specific telnet driver
        'ubiquiti_edgerouter': 'ubiquiti_edgerouter',  # No specific telnet driver
        'ubiquiti_unifiswitch': 'ubiquiti_unifiswitch',  # No specific telnet driver
        'ubiquiti_unifi_ap': 'linux',  # UniFi APs - SSH only, Linux-based
        'autodetect': 'cisco_ios_telnet',  # Default telnet fallback
    }
    
    @classmethod
    def get_show_tech_command(cls, vendor: str) -> str:
        """Get the show tech-support equivalent command for a vendor"""
        return cls.SHOW_TECH.get(vendor, cls.SHOW_TECH['unknown'])
    
    @classmethod
    def get_inventory_commands(cls, vendor: str) -> dict:
        """Get inventory commands for a vendor"""
        return cls.INVENTORY_COMMANDS.get(vendor, cls.INVENTORY_COMMANDS.get('cisco_ios', {}))
    
    @classmethod
    def get_netmiko_device_type(cls, vendor: str) -> str:
        """Get Netmiko device type for a vendor"""
        return cls.NETMIKO_DEVICE_TYPES.get(vendor, cls.NETMIKO_DEVICE_TYPES['unknown'])
    
    @classmethod
    def get_telnet_device_type(cls, vendor: str) -> str:
        """Get Netmiko telnet device type for a vendor"""
        return cls.TELNET_DEVICE_TYPES.get(vendor, cls.TELNET_DEVICE_TYPES['autodetect'])
