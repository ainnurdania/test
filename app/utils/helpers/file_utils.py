"""File utility functions for the Artalytics API."""
import os
import json
import csv


def ensure_directory_exists(directory_path):
    """Ensure directory exists, create if it doesn't.
    
    Args:
        directory_path: Path to directory
    """
    if not os.path.exists(directory_path):
        os.makedirs(directory_path)


def read_json_file(file_path):
    """Read JSON file.
    
    Args:
        file_path: Path to JSON file
        
    Returns:
        JSON data as dictionary
    """
    with open(file_path, 'r') as f:
        return json.load(f)


def write_json_file(file_path, data):
    """Write data to JSON file.
    
    Args:
        file_path: Path to JSON file
        data: Data to write
    """
    with open(file_path, 'w') as f:
        json.dump(data, f, indent=2)


def read_csv_file(file_path, delimiter=','):
    """Read CSV file.
    
    Args:
        file_path: Path to CSV file
        delimiter: CSV delimiter
        
    Returns:
        List of dictionaries representing CSV rows
    """
    data = []
    with open(file_path, 'r') as f:
        reader = csv.DictReader(f, delimiter=delimiter)
        for row in reader:
            data.append(row)
    return data


def write_csv_file(file_path, data, fieldnames=None, delimiter=','):
    """Write data to CSV file.
    
    Args:
        file_path: Path to CSV file
        data: List of dictionaries to write
        fieldnames: List of field names
        delimiter: CSV delimiter
    """
    if not fieldnames and data:
        fieldnames = data[0].keys()
        
    with open(file_path, 'w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter=delimiter)
        writer.writeheader()
        writer.writerows(data) 