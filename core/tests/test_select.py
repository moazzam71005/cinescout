"""The frozen selector's rules: which image it picks, which ones it calls acceptable, and when it declines."""
from cinescout_core.measure import ImageMetrics
from cinescout_core.select import load_config, select, window_around

CFG = load_config()


def rows(*homogeneity):
    return [ImageMetrics(n, -150 + 25 * (n - 1), h, None if h is None else 0.0, None, None, None)
            for n, h in enumerate(homogeneity, 1)]


def test_most_even_image_wins_with_its_neighbours_acceptable():
    sel = select(rows(.5, .6, .78, .80, .77, .6), CFG)
    assert (sel.image_no, sel.window, sel.abstain) == (4, [3, 4, 5], False)
    assert round(sel.margin_to_next, 6) == .02


def test_a_tie_goes_to_the_offset_nearest_zero():
    assert select(rows(.5, .5, .5, .5, .8, .8, .5), CFG).image_no == 6  # -50 Hz and -25 Hz


def test_the_acceptable_images_stop_at_a_gap_and_at_an_image_without_muscle():
    assert window_around(rows(.80, .5, .79, .80, None, .80), 4, .95) == [3, 4]


def test_two_separate_equally_good_regions_ask_for_review():
    sel = select(rows(.5, .80, .5, .5, .5, .795, .5), CFG)
    assert sel.abstain and sel.abstain_code == "rival" and "images 2 and 6" in sel.abstain_reason


def test_a_clearly_weaker_second_region_does_not():
    assert not select(rows(.5, .80, .5, .5, .5, .77, .5), CFG).abstain


def test_uneven_signal_at_every_offset_asks_for_review():
    sel = select(rows(.3, .45, .49, .4), CFG)
    assert sel.abstain and sel.abstain_code == "low_homogeneity"
    assert not select(rows(.3, .45, .50, .4), CFG).abstain  # the limit itself is still accepted


def test_a_single_measurable_image_has_no_margin():
    sel = select(rows(None, .8, None), CFG)
    assert (sel.image_no, sel.window, sel.margin_to_next) == (2, [2], None)
