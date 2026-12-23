"""The parsers must not invent or lose elements: every recall figure depends on them."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compare as c

XML = (
    "<?xml version='1.0'?><hierarchy rotation=\"0\">"
    '<node text="" content-desc="" class="android.widget.FrameLayout" clickable="true" bounds="[0,0][100,100]">'
    '<node text="Wi-Fi&#10;on" content-desc="" class="android.widget.TextView" bounds="[0,0][100,40]"/>'
    '<node text="" content-desc="7" class="android.widget.Switch" checkable="true" bounds="[80,40][100,60]"/>'
    "</node></hierarchy>"
)


def test_reference_takes_visible_labels_and_interactive_boxes():
    labels, boxes = c.reference(XML)
    assert labels == {"Wi-Fi on", "7"}
    assert boxes == [(0, 0, 100, 100), (80, 40, 100, 60)]


@pytest.mark.parametrize("parse, text, meta", [
    (c.parse_raw, XML, None),
    (c.parse_droidpath_screen, json.dumps({"screen": 'app: a\n50,50 FrameLayout "Wi-Fi\non" [tap]\n90,50 Switch "7" [tap]'}), None),
    (c.parse_mobile_mcp, 'head\n@e1 FrameLayout text="Wi-Fi\\non" at=0,0 size=100x100\n@e2 Switch label="7" at=80,40 size=20x20', None),
    (c.parse_android_mcp,
     "Label  Name      ResourceId  Class  Coordinates  Tap\n"
     "0      Wi-Fi on              a.B    (50,50)      yes\n1      7                     a.C    (90,50)      yes", None),
    (c.parse_uiautomator2,
     'device_serial: x\nandroid.widget.FrameLayout "Wi-Fi\non" [0,0,100,100] click\n  android.widget.Switch desc="7" [80,40,100,60]', None),
    (c.parse_mobilerun, 'Current\n1. FrameLayout: "Wi-Fi\non" - (0,0,100,100)\n2. Switch: "7" - (80,40,100,60)', None),
    (c.parse_agent_device, 'Page: a\n@e1 [group] "Wi-Fi\non"\n  @e2 [switch] "7"', json.dumps({
        "e1": {"x": 0, "y": 0, "width": 100, "height": 100}, "e2": {"x": 80, "y": 40, "width": 20, "height": 20}})),
])
def test_every_format_scores_full_recall_on_the_same_screen(parse, text, meta):
    labels, boxes = c.reference(XML)
    elements = parse(text, meta)
    blob = [c.squash(c.without_coordinates(label)) for e in elements for label in e.labels]
    assert c.kept_boxes(elements, boxes) == set(boxes)
    assert all(c.label_kept(label, blob) for label in labels)


def test_short_labels_do_not_match_inside_numbers_or_coordinates():
    assert not c.label_kept("7", ["row 17"])
    assert not c.label_kept("540", [c.without_coordinates("540,12 TextView")])


def test_a_dropped_element_lowers_recall():
    _, boxes = c.reference(XML)
    assert c.kept_boxes(c.parse_mobilerun('x\n1. FrameLayout: "a" - (0,0,100,100)', None), boxes) == {boxes[0]}
