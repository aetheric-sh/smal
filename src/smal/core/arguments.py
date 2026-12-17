"""Shared argument converters for SMAL commands."""

import argparse
from typing import Any


def parse_key_value(item: str) -> tuple[str, Any]:
    """Parse a key-value pair from a string in the format key=value.

    Args:
        item (str): The input string to parse.

    Returns:
        tuple[str, Any]: A tuple containing the key and the parsed value.

    """
    if "=" not in item:
        raise argparse.ArgumentTypeError(f"Invalid argument format: {item}. Expected format is key=value.")
    k, v = item.split("=", 1)
    k = k.strip().lstrip("-")  # Remove leading dashes if present
    if not k:
        raise argparse.ArgumentTypeError(f"Invalid argument key in: {item}. Key cannot be empty.")
    v = v.strip()
    if v.lower() in {"true", "false"}:
        v = v.lower() == "true"
    elif v.isdigit():
        v = int(v)
    return k, v
