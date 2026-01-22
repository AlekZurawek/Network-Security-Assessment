"""
Excel file handling for reading IP addresses and writing inventory reports.
"""

import re
import logging
from typing import List, Dict, Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

from .ip_utils import IPRangeParser

logger = logging.getLogger(__name__)


class ExcelHandler:
    """Handle reading IP addresses and writing inventory to Excel"""
    
    @staticmethod
    def read_ip_addresses(filepath: str) -> List[str]:
        """Read IP addresses from Excel file, supporting ranges and CIDR notation"""
        ip_addresses = []
        raw_entries = []
        
        try:
            wb = load_workbook(filepath, read_only=True)
            ws = wb.active
            
            # Find the IP address column (check first row for header)
            ip_col = None
            for col in range(1, ws.max_column + 1):
                cell_value = ws.cell(row=1, column=col).value
                if cell_value and 'ip' in str(cell_value).lower():
                    ip_col = col
                    break
            
            # If no header found, assume first column
            if ip_col is None:
                ip_col = 1
                start_row = 1
            else:
                start_row = 2
            
            # Read IP entries (may include ranges)
            for row in range(start_row, ws.max_row + 1):
                cell_value = ws.cell(row=row, column=ip_col).value
                if cell_value:
                    entry = str(cell_value).strip()
                    if entry:
                        raw_entries.append(entry)
            
            wb.close()
            
            # Expand all entries (ranges, CIDR, single IPs)
            for entry in raw_entries:
                expanded = IPRangeParser.expand_ip_input(entry)
                if expanded:
                    logger.info(f"Expanded '{entry}' to {len(expanded)} IP(s)")
                    ip_addresses.extend(expanded)
                else:
                    logger.warning(f"Could not parse IP entry: {entry}")
            
            # Remove duplicates while preserving order
            seen = set()
            unique_ips = []
            for ip in ip_addresses:
                if ip not in seen:
                    seen.add(ip)
                    unique_ips.append(ip)
            
            logger.info(f"Read {len(raw_entries)} entries from {filepath}, expanded to {len(unique_ips)} unique IPs")
            return unique_ips
            
        except Exception as e:
            logger.error(f"Error reading Excel file: {e}")
            raise
    
    @staticmethod
    def _sanitize_for_excel(value):
        """
        Sanitize a value for Excel by removing illegal characters.
        Excel doesn't allow certain control characters (0x00-0x1F except tab, CR, LF).
        """
        if value is None:
            return ""
        if not isinstance(value, str):
            return value
        
        # Remove illegal XML characters that Excel can't handle
        # Keep tab (0x09), newline (0x0A), carriage return (0x0D)
        cleaned = re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', '', value)
        # Also remove any other problematic characters
        cleaned = cleaned.replace('\x00', '')
        # Limit length to prevent Excel issues
        if len(cleaned) > 32000:
            cleaned = cleaned[:32000] + "... (truncated)"
        return cleaned
    
    @staticmethod
    def write_inventory(devices: List[Any], filepath: str):
        """Write device inventory to Excel file with separate sheets per device category"""
        wb = Workbook()
        
        # Define categories and their sheet order
        categories = ['Router', 'Switch', 'Access Point', 'WLC', 'Firewall', 'Uncategorized']
        
        # Group devices by category
        devices_by_category = {cat: [] for cat in categories}
        for device in devices:
            category = device.device_category if device.device_category in categories else 'Uncategorized'
            devices_by_category[category].append(device)
        
        # Define headers (without Category column since each sheet is a category)
        headers = [
            "IP Address", "Hostname", "Vendor", "Model", "Serial Number",
            "Firmware Version", "CPU Usage", "Memory Total", "Memory Used",
            "Memory %", "Uptime", "Reachable", "Login Status", "Enable Status", 
            "Config Pull", "Show Tech", "Overall Status", "Error Message", "Collection Time"
        ]
        
        # Style definitions
        header_font = Font(bold=True, color="FFFFFF")
        header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
        success_fill = PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid")
        partial_fill = PatternFill(start_color="FFEB9C", end_color="FFEB9C", fill_type="solid")
        fail_fill = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")
        auth_fail_fill = PatternFill(start_color="FCE4D6", end_color="FCE4D6", fill_type="solid")
        border = Border(
            left=Side(style='thin'),
            right=Side(style='thin'),
            top=Side(style='thin'),
            bottom=Side(style='thin')
        )
        
        # Category-specific header colors
        category_colors = {
            'Router': "2E7D32",       # Green
            'Switch': "1565C0",       # Blue
            'Access Point': "7B1FA2", # Purple
            'WLC': "F57C00",          # Orange
            'Firewall': "C62828",     # Red
            'Uncategorized': "616161", # Gray
        }
        
        column_widths = [15, 20, 15, 20, 20, 20, 20, 15, 15, 12, 30, 10, 12, 12, 12, 12, 12, 50, 20]
        
        # Remove default sheet
        default_sheet = wb.active
        
        # Create Summary sheet first
        summary_ws = wb.create_sheet("Summary", 0)
        summary_ws['A1'] = "Device Inventory Summary"
        summary_ws['A1'].font = Font(bold=True, size=14)
        summary_ws['A3'] = "Category"
        summary_ws['B3'] = "Count"
        summary_ws['C3'] = "Success"
        summary_ws['D3'] = "Partial"
        summary_ws['E3'] = "Failed"
        for col in range(1, 6):
            summary_ws.cell(row=3, column=col).font = Font(bold=True)
            summary_ws.cell(row=3, column=col).fill = header_fill
            summary_ws.cell(row=3, column=col).font = header_font
            summary_ws.cell(row=3, column=col).border = border
        
        summary_row = 4
        total_devices = 0
        total_success = 0
        total_partial = 0
        total_failed = 0
        
        # Create a sheet for each category that has devices
        sheets_created = 0
        for category in categories:
            category_devices = devices_by_category[category]
            
            if not category_devices:
                # Still add to summary with zero count
                summary_ws.cell(row=summary_row, column=1).value = category
                summary_ws.cell(row=summary_row, column=2).value = 0
                summary_ws.cell(row=summary_row, column=3).value = 0
                summary_ws.cell(row=summary_row, column=4).value = 0
                summary_ws.cell(row=summary_row, column=5).value = 0
                for col in range(1, 6):
                    summary_ws.cell(row=summary_row, column=col).border = border
                summary_row += 1
                continue
            
            # Create sheet for this category
            sheet_name = category[:31]  # Excel max sheet name length
            ws = wb.create_sheet(sheet_name)
            sheets_created += 1
            
            # Get category-specific header color
            cat_color = category_colors.get(category, "4472C4")
            cat_header_fill = PatternFill(start_color=cat_color, end_color=cat_color, fill_type="solid")
            
            # Write headers
            for col, header in enumerate(headers, 1):
                cell = ws.cell(row=1, column=col)
                cell.value = header
                cell.font = header_font
                cell.fill = cat_header_fill
                cell.alignment = Alignment(horizontal='center')
                cell.border = border
            
            # Set column widths
            for col, width in enumerate(column_widths, 1):
                ws.column_dimensions[ws.cell(row=1, column=col).column_letter].width = width
            
            # Write device data
            success_count = 0
            partial_count = 0
            fail_count = 0
            
            for row_num, device in enumerate(category_devices, 2):
                row_data = [
                    device.ip_address,
                    device.hostname,
                    device.vendor,
                    device.model,
                    device.serial_number,
                    device.firmware_version,
                    device.cpu_usage,
                    device.memory_total,
                    device.memory_used,
                    device.memory_percent,
                    device.uptime,
                    device.reachable,
                    device.login_status,
                    device.enable_status,
                    device.config_pull_status,
                    device.show_tech_status,
                    device.status,
                    ExcelHandler._sanitize_for_excel(device.error_message),
                    device.collection_time,
                ]
                
                for col, value in enumerate(row_data, 1):
                    cell = ws.cell(row=row_num, column=col)
                    cell.value = ExcelHandler._sanitize_for_excel(value) if isinstance(value, str) else value
                    cell.border = border
                
                # Color based on status
                status_col = 17  # Overall Status column
                if device.status == "Success":
                    ws.cell(row=row_num, column=status_col).fill = success_fill
                    success_count += 1
                elif device.status == "Partial":
                    ws.cell(row=row_num, column=status_col).fill = partial_fill
                    partial_count += 1
                elif device.status == "Failed":
                    # Different color for auth failures vs unreachable
                    if device.login_status == "Auth Failed":
                        ws.cell(row=row_num, column=status_col).fill = auth_fail_fill
                    else:
                        ws.cell(row=row_num, column=status_col).fill = fail_fill
                    fail_count += 1
            
            # Add summary row data
            summary_ws.cell(row=summary_row, column=1).value = category
            summary_ws.cell(row=summary_row, column=2).value = len(category_devices)
            summary_ws.cell(row=summary_row, column=3).value = success_count
            summary_ws.cell(row=summary_row, column=4).value = partial_count
            summary_ws.cell(row=summary_row, column=5).value = fail_count
            
            # Apply colors to summary row
            if success_count == len(category_devices):
                summary_ws.cell(row=summary_row, column=2).fill = success_fill
            elif fail_count == len(category_devices):
                summary_ws.cell(row=summary_row, column=2).fill = fail_fill
            else:
                summary_ws.cell(row=summary_row, column=2).fill = partial_fill
            
            for col in range(1, 6):
                summary_ws.cell(row=summary_row, column=col).border = border
            
            summary_row += 1
            total_devices += len(category_devices)
            total_success += success_count
            total_partial += partial_count
            total_failed += fail_count
            
            # Freeze top row
            ws.freeze_panes = 'A2'
            
            # Add auto-filter
            if len(category_devices) > 0:
                ws.auto_filter.ref = ws.dimensions
        
        # Add totals to summary
        summary_ws.cell(row=summary_row, column=1).value = "TOTAL"
        summary_ws.cell(row=summary_row, column=1).font = Font(bold=True)
        summary_ws.cell(row=summary_row, column=2).value = total_devices
        summary_ws.cell(row=summary_row, column=2).font = Font(bold=True)
        summary_ws.cell(row=summary_row, column=3).value = total_success
        summary_ws.cell(row=summary_row, column=4).value = total_partial
        summary_ws.cell(row=summary_row, column=5).value = total_failed
        for col in range(1, 6):
            summary_ws.cell(row=summary_row, column=col).border = border
        
        # Set summary column widths
        summary_ws.column_dimensions['A'].width = 15
        summary_ws.column_dimensions['B'].width = 10
        summary_ws.column_dimensions['C'].width = 10
        summary_ws.column_dimensions['D'].width = 10
        summary_ws.column_dimensions['E'].width = 10
        
        # Remove the default empty sheet if we created other sheets
        if sheets_created > 0 and 'Sheet' in wb.sheetnames:
            del wb['Sheet']
        
        wb.save(filepath)
        logger.info(f"Inventory saved to {filepath} with {sheets_created} category sheets")
    
    @staticmethod
    def write_api_inventory(api_devices: Dict[str, List[Any]], filepath: str, append: bool = True):
        """Write API-collected device inventory to Excel"""
        if append and Path(filepath).exists():
            try:
                wb = load_workbook(filepath)
            except Exception:
                wb = Workbook()
        else:
            wb = Workbook()
        
        # Define headers for API devices
        headers = [
            "Hostname", "IP Address", "MAC Address", "Serial Number", "Model",
            "Firmware", "Device Type", "Status", "Site/Network", "Tags",
            "Uptime", "Last Seen", "Extra Info", "Collection Time", "Errors"
        ]
        
        # Style definitions
        header_font = Font(bold=True, color="FFFFFF")
        header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
        border = Border(
            left=Side(style='thin'),
            right=Side(style='thin'),
            top=Side(style='thin'),
            bottom=Side(style='thin')
        )
        
        # Platform-specific colors
        platform_colors = {
            'catalyst_center': "00796B",  # Teal
            'meraki': "E65100",            # Orange
            'mist': "1565C0",              # Blue
        }
        
        column_widths = [20, 15, 18, 20, 20, 15, 15, 12, 20, 25, 15, 20, 30, 20, 30]
        
        sheets_created = 0
        for platform, devices in api_devices.items():
            if not devices:
                continue
            
            # Filter out error-only entries
            valid_devices = [d for d in devices if d.hostname != 'Unknown' or not d.error_message]
            all_devices = devices  # Keep all for sheet
            
            if not all_devices:
                continue
            
            # Create sheet name
            sheet_name = platform.replace('_', ' ').title()[:31]
            
            # Remove existing sheet if it exists
            if sheet_name in wb.sheetnames:
                del wb[sheet_name]
            
            ws = wb.create_sheet(sheet_name)
            sheets_created += 1
            
            # Get platform-specific header color
            plat_color = platform_colors.get(platform, "4472C4")
            plat_header_fill = PatternFill(start_color=plat_color, end_color=plat_color, fill_type="solid")
            
            # Write headers
            for col, header in enumerate(headers, 1):
                cell = ws.cell(row=1, column=col)
                cell.value = header
                cell.font = header_font
                cell.fill = plat_header_fill
                cell.alignment = Alignment(horizontal='center')
                cell.border = border
            
            # Set column widths
            for col, width in enumerate(column_widths, 1):
                ws.column_dimensions[ws.cell(row=1, column=col).column_letter].width = width
            
            # Write device data
            for row_num, device in enumerate(all_devices, 2):
                row_data = [
                    device.hostname,
                    device.ip_address,
                    device.mac_address,
                    device.serial_number,
                    device.model,
                    device.firmware_version,
                    device.device_type,
                    device.status,
                    device.site,
                    device.tags,
                    device.uptime,
                    device.last_seen,
                    device.extra_info,
                    device.collection_time,
                    device.error_message,
                ]
                
                for col, value in enumerate(row_data, 1):
                    cell = ws.cell(row=row_num, column=col)
                    cell.value = ExcelHandler._sanitize_for_excel(value) if isinstance(value, str) else value
                    cell.border = border
            
            # Freeze top row
            ws.freeze_panes = 'A2'
            
            # Add auto-filter
            if len(all_devices) > 0:
                ws.auto_filter.ref = ws.dimensions
            
            logger.info(f"Platform '{sheet_name}': {len(valid_devices)} devices")
        
        if sheets_created > 0:
            # Ensure there's at least one sheet
            if not wb.sheetnames:
                wb.create_sheet("Empty")
            
            # Remove default sheet if it exists and we have other sheets
            if 'Sheet' in wb.sheetnames and len(wb.sheetnames) > 1:
                del wb['Sheet']
            
            wb.save(filepath)
            logger.info(f"API inventory saved/updated in {filepath} with {sheets_created} platform sheets")
        else:
            logger.warning("No API devices to write")


# Import Path for the write_api_inventory method
from pathlib import Path
