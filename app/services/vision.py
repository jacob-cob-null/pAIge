import io
import base64
from PIL import Image
from typing import Tuple

def process_image_for_llm(image_bytes: bytes, max_dim: int = 2048) -> str:
    """
    Resizes image preserving aspect ratio and returns base64 string.
    Standardizes image for consistent LLM coordinate extraction.
    """
    img = Image.open(io.BytesIO(image_bytes))
    
    # Simple normalization: Convert to RGB and scale if too large
    if img.mode != "RGB":
        img = img.convert("RGB")
        
    width, height = img.size
    if max(width, height) > max_dim:
        scale = max_dim / max(width, height)
        new_size = (int(width * scale), int(height * scale))
        img = img.resize(new_size, Image.LANCZOS)
        
    # Convert to base64
    buffered = io.BytesIO()
    img.save(buffered, format="JPEG", quality=85)
    return base64.b64encode(buffered.getvalue()).decode("utf-8")

def get_image_size(image_bytes: bytes) -> Tuple[int, int]:
    """Returns (width, height) of the image."""
    img = Image.open(io.BytesIO(image_bytes))
    return img.size
