from unittest.mock import patch, MagicMock
from app.services.renderer import render

@patch("app.services.renderer.convert_from_bytes")
def test_render_no_filters_returns_raw_bytes(mock_convert):
    pdf_bytes = b"%PDF-1.4 mock raw"
    result = render(pdf_bytes, filter_config={})
    
    assert result == pdf_bytes
    mock_convert.assert_not_called()

@patch("app.services.renderer.convert_from_bytes")
def test_render_with_filters(mock_convert):
    # Mocking PIL images and pdf2image
    mock_image = MagicMock()
    mock_image.save = MagicMock()
    mock_convert.return_value = [mock_image]
    
    pdf_bytes = b"%PDF-1.4 input"
    filter_config = {"DirtyRollers": 0.5}
    
    # We patch the apply function to avoid triggering cv2/augraphy
    with patch("app.services.renderer.apply_augraphy_filters", return_value=mock_image):
        result = render(pdf_bytes, filter_config=filter_config, dpi=100)
    
    # The output is whatever the mocked image.save produces in the BytesIO. 
    # Because MagicMock.save writes nothing to the BytesIO naturally, it returns empty bytes
    assert isinstance(result, bytes)
    mock_convert.assert_called_once_with(pdf_bytes, dpi=100)
    mock_image.save.assert_called_once()

@patch("app.services.renderer.convert_from_bytes")
def test_render_with_variability(mock_convert):
    mock_image = MagicMock()
    mock_convert.return_value = [mock_image]
    
    pdf_bytes = b"%PDF-1.4 variability"
    filter_config = {"DirtyRollers": 0.5}
    
    with patch("app.services.renderer.apply_augraphy_filters", return_value=mock_image) as mock_apply:
        render(pdf_bytes, filter_config=filter_config, variability=0.8)
    
    # Check that variability was passed to apply_augraphy_filters
    mock_apply.assert_called_once_with(mock_image, filter_config, 0.8)
