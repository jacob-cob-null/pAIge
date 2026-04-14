import io
import logging
import random
from typing import Dict, Any

# Set up logging
logger = logging.getLogger(__name__)

try:
    from pdf2image import convert_from_bytes
    import numpy as np
    from PIL import Image
    import augraphy
    from augraphy import AugraphyPipeline
    DEPENDENCIES_INSTALLED = True
except ImportError as e:
    logger.warning(f"Optional dependencies for visual rendering missing: {e}. Filters will be skipped.")
    DEPENDENCIES_INSTALLED = False

from app.config import settings
from app.models.filters import VALID_AUGRAPHY_FILTERS

# Guardrails to keep outputs realistic and still machine-readable.
MAX_VARIABILITY = 0.6
FILTER_INTENSITY_CAPS = {
    "BadPhotoCopy": 0.35,
    "Faxify": 0.30,
    "DirtyRollers": 0.40,
    "Folding": 0.35,
    "Markup": 0.25,
    "Scribbles": 0.20,
    "InkBleed": 0.30,
    "LightingGradient": 0.35,
    "NoiseTexturize": 0.30,
    "Geometric": 0.25,
    "Gamma": 0.25,
}

def apply_augraphy_filters(image: "Image.Image", filter_config: Dict[str, float], variability: float = 0.5) -> "Image.Image":
    """
    Applies Augraphy augmentations to a PIL Image based on the provided configuration.
    Converts between PIL (RGB) and OpenCV (BGR) formats internally.
    """
    if not DEPENDENCIES_INSTALLED:
        return image

    image_np = np.array(image)
    if len(image_np.shape) == 3 and image_np.shape[2] == 3:
        image_np = image_np[:, :, ::-1]
        
    augmentations = []
    safe_variability = max(0.0, min(MAX_VARIABILITY, float(variability)))
    for filter_name, intensity in filter_config.items():
        if filter_name not in VALID_AUGRAPHY_FILTERS:
            logger.warning(f"Filter '{filter_name}' skipped: not in the approved VALID_AUGRAPHY_FILTERS list.")
            continue
            
        # Case-insensitive lookup and common variations
        target_name = filter_name
        if not hasattr(augraphy, target_name):
            # Try some common variations if the exact name isn't found
            variations = [filter_name.capitalize(), filter_name.replace(" ", "")]
            for var in variations:
                if hasattr(augraphy, var):
                    target_name = var
                    break
        
        if hasattr(augraphy, target_name):
            aug_class = getattr(augraphy, target_name)
            try:
                # Randomize execution probability within conservative readability bounds.
                configured = max(0.01, min(1.0, float(intensity)))
                capped = min(configured, FILTER_INTENSITY_CAPS.get(filter_name, 0.45))
                max_intensity = max(0.01, capped)
                lower_bound = max_intensity * (1.0 - safe_variability)
                variation_p = random.uniform(lower_bound, max_intensity)
                aug_instance = aug_class(p=variation_p)
                augmentations.append(aug_instance)
            except Exception as e:
                logger.debug(f"Failed to initialize filter {target_name}: {e}")
        else:
            logger.warning(f"Filter '{filter_name}' not found in augraphy library.")
                
    if augmentations:
        try:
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
        except Exception as e:
            logger.error(f"Augraphy pipeline execution failed: {e}")
            return image

    return image

def render(pdf_bytes: bytes, filter_config: Dict[str, float], variability: float = 0.5, dpi: int = None) -> bytes:
    """
    Rasterizes a PDF into images, applies Augraphy augmentations, and re-compiles to PDF bytes
    to simulate physical printing and scanning distortions.
    """
    if not filter_config:
        return pdf_bytes
        
    if not DEPENDENCIES_INSTALLED:
        logger.error("Cannot render visually: dependencies (pdf2image, augraphy, numpy, PIL) not installed.")
        return pdf_bytes

    dpi = dpi or settings.DEFAULT_DPI
    
    try:
        images = convert_from_bytes(pdf_bytes, dpi=dpi)
    except Exception as e:
        logger.error(f"Failed to rasterize PDF: {e}. Ensure 'poppler' is installed and in your PATH.")
        return pdf_bytes
    
    if not images:
        logger.warning("No images returned from PDF rasterization.")
        return pdf_bytes
        
    processed_images = [apply_augraphy_filters(img, filter_config, variability) for img in images]
    
    output = io.BytesIO()
    try:
        processed_images[0].save(
            output,
            format="PDF",
            save_all=True,
            append_images=processed_images[1:],
            resolution=dpi
        )
    except Exception as e:
        logger.error(f"Failed to save augmented images back to PDF: {e}")
        return pdf_bytes
    
    return output.getvalue()
