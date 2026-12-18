import re

def is_response_key(value: str) -> bool:
    
    return value == "default" or re.fullmatch(
        r"[1-5](?:[0-9]{2}|XX)",
        value,
    ) is not None
