"""The pictures a reader judges by: what is coloured, where, and on which scale. Synthetic images only."""
import base64
import io

import numpy as np
import pytest
from PIL import Image

from cinescout_core.render import (BAND, CONTOUR, heart_box, render_agreement, render_image, render_null_map,
                                   render_overlay, series_window)
from cinescout_core.segment import MYO

WIN = (0.0, 100.0)


def pixels(uri):
    head, data = uri.split(",", 1)
    assert head == "data:image/png;base64"
    return np.asarray(Image.open(io.BytesIO(base64.b64decode(data))))


def square(shape=(40, 40), at=slice(10, 20)):
    mask = np.zeros(shape, np.uint8)
    mask[at, at] = MYO
    return mask


def test_every_image_of_a_series_uses_the_same_brightness_scale():
    dark, bright = np.full((10, 10), 10.0), np.full((10, 10), 200.0)
    win = series_window([dark, bright])
    assert pixels(render_image(dark, win)).max() == 0 and pixels(render_image(bright, win)).min() == 255


def test_a_flat_series_is_drawn_without_dividing_by_zero():
    flat = np.full((10, 10), 5.0)
    assert pixels(render_image(flat, series_window([flat]))).shape == (10, 10)


def test_overlay_marks_only_dark_heart_muscle():
    img, mask = np.full((40, 40), 100.0), square()
    img[13:15, 13:15] = 1          # a dark band in the muscle
    img[30:34, 30:34] = 1          # dark, but outside the heart
    out = pixels(render_overlay(img, mask, WIN))
    assert tuple(out[13, 13]) == (*BAND, 170)
    assert tuple(out[10, 10]) == (*CONTOUR, 255)
    assert out[17, 17, 3] == 0     # healthy muscle stays uncovered
    assert out[mask != MYO][:, 3].max() == 0


def test_overlay_without_heart_muscle_is_empty():
    assert pixels(render_overlay(np.ones((20, 20)), np.zeros((20, 20), np.uint8), WIN)).max() == 0


def test_agreement_is_more_solid_where_more_images_agree():
    a = pixels(render_agreement(np.array([[0, 0.5, 1.0]])))[0, :, 3]
    assert a[0] == 0 < a[1] < a[2]


def test_null_map_is_blue_below_zero_white_at_zero_and_red_above():
    out = pixels(render_null_map(np.array([[-150.0, 0.0, 150.0, 900.0]]), np.ones((1, 4), bool)))
    assert out[0].tolist() == [[0, 0, 255], [255, 255, 255], [255, 0, 0], [255, 0, 0]]


@pytest.mark.parametrize("at", [slice(0, 8), slice(32, 40), slice(15, 25)])
def test_heart_close_up_stays_inside_the_image_and_holds_the_heart(at):
    x0, y0, x1, y1 = heart_box(square(at=at))
    assert 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1
    assert x0 * 40 <= at.start and x1 * 40 >= at.stop - 1
    assert x1 - x0 == pytest.approx(y1 - y0, abs=1e-3)


def test_no_close_up_without_a_heart():
    assert heart_box(np.zeros((20, 20), np.uint8)) is None
