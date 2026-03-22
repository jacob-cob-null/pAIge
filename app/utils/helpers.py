import json
import re

def clean_json_response(response: str) -> str:
    """
    Finds the first '{' and last '}' in the response and extracts the substring.
    This is much more robust than simple prefix/suffix stripping as it handles
    extra conversational text before or after the JSON block.
    """
    response = response.strip()
    
    # Try to find the start and end of the JSON object
    match = re.search(r'\{.*\}', response, re.DOTALL)
    if match:
        return match.group(0)
    
    # Fallback: just return the stripped response
    return response

def parse_json_safely(text: str) -> dict:
    """
    Attempts to parse JSON from a string after cleaning it.
    Returns an empty dict if it fails.
    """
    cleaned = clean_json_response(text)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        return {}
