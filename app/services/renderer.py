import io
from typing import Dict, Any
import random

try:
    from pdf2image import convert_from_bytes
    import numpy as np
    from PIL import Image
    import augraphy
    from augraphy import AugraphyPipeline
except ImportError:
    pass

from app.config import settings

def apply_augraphy_filters(image: "Image.Image", filter_config: Dict[str, float], variability: float = 0.5) -> "Image.Image":
    """
    Applies Augraphy augmentations to a PIL Image based on the provided configuration.
    Converts between PIL (RGB) and OpenCV (BGR) formats internally.
    """
    image_np = np.array(image)
    if len(image_np.shape) == 3 and image_np.shape[2] == 3:
        image_np = image_np[:, :, ::-1]
        
    augmentations = []
    for filter_name, intensity in filter_config.items():
        if hasattr(augraphy, filter_name):
            aug_class = getattr(augraphy, filter_name)
            try:
                # Randomize execution probability scaled by the 'variability' parameter
                max_intensity = max(0.01, min(1.0, float(intensity)))
                lower_bound = max_intensity * (1.0 - variability)
                variation_p = random.uniform(lower_bound, max_intensity)
                aug_instance = aug_class(p=variation_p)
                augmentations.append(aug_instance)
            except Exception:
                pass
                
    if augmentations:
        # Assign to post_phase so environmental texturing (like Lighting, Folds) renders universally over the background
        pipeline = AugraphyPipeline(post_phase=augmentations)
        result = pipeline(image_np)
        
        # Handle different return types from various Augraphy versions
        if isinstance(result, tuple):
            processed_np = result[0]
        elif isinstance(result, dict) and 'output' in result:
            processed_np = result['output']
        else:
            processed_np = result

        if len(processed_np.shape) == 3 and processed_np.shape[2] == 3:
            processed_np = processed_np[:, :, ::-1]
        
        processed_np = np.ascontiguousarray(processed_np, dtype=np.uint8)
        return Image.fromarray(processed_np)

    return image

def render(pdf_bytes: bytes, filter_config: Dict[str, float], variability: float = 0.5, dpi: int = None) -> bytes:
    """
    Rasterizes a PDF into images, applies Augraphy augmentations, and re-compiles to PDF bytes
    to simulate physical printing and scanning distortions.
    """
    if not filter_config:
        return pdf_bytes
        
    dpi = dpi or settings.DEFAULT_DPI
    images = convert_from_bytes(pdf_bytes, dpi=dpi)
    
    if not images:
        return pdf_bytes
        
    processed_images = [apply_augraphy_filters(img, filter_config, variability) for img in images]
    
    output = io.BytesIO()
    processed_images[0].save(
        output,
        format="PDF",
        save_all=True,
        append_images=processed_images[1:],
        resolution=dpi
    )
    
    return output.getvalue()
