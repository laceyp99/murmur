from types import SimpleNamespace

import pytest

from src.settings_theme import SignalSlider


@pytest.mark.parametrize(
    ("x", "expected"),
    [(0, 0), (12, 0), (87, 0.25), (162, 0.5), (312, 1), (324, 1)],
)
@pytest.mark.parametrize("scaling", [1, 1.5])
def test_slider_click_maps_the_inset_track_to_its_range(x, expected, scaling):
    slider = SignalSlider.__new__(SignalSlider)
    slider._state = "normal"
    slider._current_width = 324
    slider._reverse_widget_scaling = lambda value: value / scaling
    values = []
    slider._update_value = lambda value: values.append(min(1, max(0, value)))

    slider._clicked(SimpleNamespace(x=x * scaling))

    assert values == [pytest.approx(expected)]
