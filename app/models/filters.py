from typing import Dict, Any
from pydantic import BaseModel, model_validator

# Valid augraphy filters for basic matching
VALID_AUGRAPHY_FILTERS = {
    "InkBleed", "DirtyRollers", "Folding", "WaterMark", 
    "Scribbles", "LightingGradient", "Faxify", "Markup",
    "BindingsAndFasteners", "BadPhotoCopy", "Gamma",
    "Geometric", "NoiseTexturize", "BrightnessTexturize"
}

class FilterConfig(BaseModel):
    filters: Dict[str, float]
    
    @model_validator(mode='before')
    @classmethod
    def validate_filter_names_and_intensity(cls, data: Any):
        if isinstance(data, dict):
            filters = data.get('filters', {})
            for name, intensity in filters.items():
                if name not in VALID_AUGRAPHY_FILTERS:
                    raise ValueError(f"Invalid filter name: {name}")
                if not (0.0 <= intensity <= 1.0):
                    raise ValueError(f"Intensity for {name} must be between 0.0 and 1.0")
        return data
