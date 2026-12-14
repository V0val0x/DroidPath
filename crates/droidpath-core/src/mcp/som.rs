//! Set-of-Mark overlay for `auto_vision_fallback`: numbered boxes around the
//! clickable nodes, drawn on the compressed screenshot.
//!
//! The overlay is drawn on the host, so it works with every daemon that has
//! `hybrid_vision`.

use std::io::Cursor;

use base64::{engine::general_purpose::STANDARD, Engine};
use image::{codecs::jpeg::JpegEncoder, Rgb, RgbImage};
use serde::Serialize;

use crate::protocol::ShadowCompactNode;
use crate::shadow_dom::{BoundsRect, ShadowTreeIndex};

/// More boxes than this hide the picture they are meant to explain.
pub const MAX_MARKS: usize = 40;
/// Fewer labelled nodes than this and the tree alone is unlikely to be enough.
pub const MIN_LABELLED_NODES: usize = 5;
/// Consecutive "element not found" answers that trigger the fallback.
pub const MISS_THRESHOLD: u32 = 2;

const PALETTE: [[u8; 3]; 6] = [
    [214, 39, 40],
    [31, 119, 180],
    [44, 140, 44],
    [148, 73, 189],
    [200, 90, 0],
    [0, 130, 140],
];

/// 3x5 bitmap digits, one byte per row, lowest three bits used.
const DIGITS: [[u8; 5]; 10] = [
    [7, 5, 5, 5, 7],
    [2, 6, 2, 2, 7],
    [7, 1, 7, 4, 7],
    [7, 1, 7, 1, 7],
    [5, 5, 7, 1, 1],
    [7, 4, 7, 1, 7],
    [7, 4, 7, 5, 7],
    [7, 1, 2, 2, 2],
    [7, 5, 7, 5, 7],
    [7, 5, 7, 1, 7],
];

/// One numbered box. Coordinates are device pixels, ready for a tap.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Mark {
    pub mark: usize,
    pub label: String,
    pub center_x: i32,
    pub center_y: i32,
    #[serde(skip)]
    pub rect: BoundsRect,
}

/// Why the fallback fired, or `None` when the tree is good enough on its own.
pub fn fallback_reason(nodes: &[ShadowCompactNode], misses: u32) -> Option<&'static str> {
    if misses >= MISS_THRESHOLD {
        return Some("consecutive_misses");
    }
    let labelled = nodes
        .iter()
        .filter(|n| !n.text.trim().is_empty() || !n.content_desc.trim().is_empty())
        .count();
    (labelled < MIN_LABELLED_NODES).then_some("sparse_tree")
}

/// Numbers the enabled clickable nodes in tree order, starting from 1.
pub fn clickable_marks(nodes: &[ShadowCompactNode]) -> Vec<Mark> {
    nodes
        .iter()
        .filter(|n| n.clickable && n.enabled)
        .filter_map(|n| {
            let rect = ShadowTreeIndex::parse_bounds_rect(&n.bounds)?;
            (rect.max_x > rect.min_x && rect.max_y > rect.min_y).then_some((n, rect))
        })
        .take(MAX_MARKS)
        .enumerate()
        .map(|(i, (n, rect))| Mark {
            mark: i + 1,
            label: mark_label(n, rect, nodes),
            center_x: n.center_x,
            center_y: n.center_y,
            rect,
        })
        .collect()
}

/// The node's own label, else the first label inside its box (list rows keep
/// their text in children), else its resource id.
fn mark_label(node: &ShadowCompactNode, rect: BoundsRect, nodes: &[ShadowCompactNode]) -> String {
    fn own(n: &ShadowCompactNode) -> Option<&String> {
        [&n.text, &n.content_desc]
            .into_iter()
            .find(|s| !s.trim().is_empty())
    }
    let inside = |n: &&ShadowCompactNode| {
        ShadowTreeIndex::parse_bounds_rect(&n.bounds).is_some_and(|b| {
            b.min_x >= rect.min_x
                && b.min_y >= rect.min_y
                && b.max_x <= rect.max_x
                && b.max_y <= rect.max_y
        })
    };
    own(node)
        .or_else(|| nodes.iter().filter(inside).find_map(own))
        .unwrap_or(&node.resource_id)
        .clone()
}

/// Label of `node` for checks: its own, or the first one inside its box.
pub fn label_of(node: &ShadowCompactNode, nodes: &[ShadowCompactNode]) -> String {
    match ShadowTreeIndex::parse_bounds_rect(&node.bounds) {
        Some(rect) => mark_label(node, rect, nodes),
        None => node.text.clone(),
    }
}

/// Draws `marks` on a base64 JPEG and returns a base64 JPEG of the same size.
/// `device_width` is the screen width that the mark coordinates refer to.
pub fn annotate_jpeg(
    data_base64: &str,
    marks: &[Mark],
    device_width: i32,
    quality: i32,
) -> Result<String, String> {
    let bytes = STANDARD.decode(data_base64).map_err(|e| e.to_string())?;
    let mut img = image::load_from_memory_with_format(&bytes, image::ImageFormat::Jpeg)
        .map_err(|e| e.to_string())?
        .to_rgb8();
    let scale = f64::from(img.width()) / f64::from(device_width.max(1));
    for m in marks {
        let color = Rgb(PALETTE[(m.mark - 1) % PALETTE.len()]);
        let px = |v: i32| (f64::from(v) * scale).round() as i32;
        let (x1, y1) = (px(m.rect.min_x), px(m.rect.min_y));
        let (x2, y2) = (px(m.rect.max_x) - 1, px(m.rect.max_y) - 1);
        for t in 0..2 {
            fill(&mut img, x1, y1 + t, x2, y1 + t, color);
            fill(&mut img, x1, y2 - t, x2, y2 - t, color);
            fill(&mut img, x1 + t, y1, x1 + t, y2, color);
            fill(&mut img, x2 - t, y1, x2 - t, y2, color);
        }
        draw_badge(&mut img, x1, y1, m.mark, color);
    }
    let mut out = Cursor::new(Vec::new());
    JpegEncoder::new_with_quality(&mut out, quality.clamp(10, 85) as u8)
        .encode_image(&img)
        .map_err(|e| e.to_string())?;
    Ok(STANDARD.encode(out.into_inner()))
}

/// Fills an inclusive rectangle, ignoring everything outside the image.
fn fill(img: &mut RgbImage, x1: i32, y1: i32, x2: i32, y2: i32, color: Rgb<u8>) {
    let (w, h) = (img.width() as i32, img.height() as i32);
    for y in y1.max(0)..=y2.min(h - 1) {
        for x in x1.max(0)..=x2.min(w - 1) {
            img.put_pixel(x as u32, y as u32, color);
        }
    }
}

fn draw_badge(img: &mut RgbImage, x: i32, y: i32, number: usize, color: Rgb<u8>) {
    const CELL: i32 = 2;
    let text = number.to_string();
    let width = text.len() as i32 * 4 * CELL + CELL;
    // Keep the badge on screen for boxes that start at the right or bottom edge.
    let x = x.clamp(0, (img.width() as i32 - width).max(0));
    let y = y.clamp(0, (img.height() as i32 - 7 * CELL).max(0));
    fill(img, x, y, x + width - 1, y + 7 * CELL - 1, color);
    for (i, digit) in text.bytes().enumerate() {
        for (row, bits) in DIGITS[(digit - b'0') as usize].iter().enumerate() {
            for col in 0..3 {
                if bits & (4 >> col) != 0 {
                    let cx = x + CELL + (i as i32 * 4 + col) * CELL;
                    let cy = y + CELL + row as i32 * CELL;
                    fill(img, cx, cy, cx + CELL - 1, cy + CELL - 1, Rgb([255; 3]));
                }
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn node(text: &str, bounds: &str, clickable: bool) -> ShadowCompactNode {
        serde_json::from_value(serde_json::json!({
            "index": 0, "text": text, "resource_id": "", "content_desc": "",
            "class": "View", "clickable": clickable, "scrollable": false,
            "bounds": bounds, "center_x": 10, "center_y": 10
        }))
        .unwrap()
    }

    fn white_jpeg(w: u32, h: u32) -> String {
        let mut out = Cursor::new(Vec::new());
        JpegEncoder::new_with_quality(&mut out, 80)
            .encode_image(&RgbImage::from_pixel(w, h, Rgb([255; 3])))
            .unwrap();
        STANDARD.encode(out.into_inner())
    }

    #[test]
    fn reason_depends_on_labels_and_misses() {
        let sparse = vec![node("a", "[0,0][10,10]", true)];
        let rich: Vec<_> = (0..6)
            .map(|i| node(&format!("n{i}"), "[0,0][10,10]", true))
            .collect();
        assert_eq!(fallback_reason(&sparse, 0), Some("sparse_tree"));
        assert_eq!(fallback_reason(&rich, 0), None);
        assert_eq!(fallback_reason(&rich, 1), None);
        assert_eq!(fallback_reason(&rich, 2), Some("consecutive_misses"));
    }

    #[test]
    fn marks_only_usable_clickable_nodes_up_to_the_cap() {
        let mut nodes = vec![
            node("skip", "[0,0][10,10]", false),
            node("flat", "[0,0][0,10]", true),
            node("ok", "[0,0][10,10]", true),
        ];
        let marks = clickable_marks(&nodes);
        assert_eq!(marks.len(), 1);
        assert_eq!((marks[0].mark, marks[0].label.as_str()), (1, "ok"));
        nodes.extend((0..100).map(|_| node("x", "[0,0][10,10]", true)));
        assert_eq!(clickable_marks(&nodes).len(), MAX_MARKS);
    }

    #[test]
    fn a_row_takes_its_label_from_the_text_inside_it() {
        let marks = clickable_marks(&[
            node("", "[0,0][100,100]", true),
            node("outside", "[0,200][100,300]", false),
            node("Battery", "[10,10][90,40]", false),
        ]);
        assert_eq!(marks[0].label, "Battery");
    }

    #[test]
    fn annotate_scales_boxes_and_survives_offscreen_bounds() {
        // Device 1080 px wide, frame 270 px wide: scale 1/4.
        let marks = clickable_marks(&[
            node("a", "[400,400][800,800]", true),
            node("off", "[-50,5000][3000,9000]", true),
        ]);
        let out = annotate_jpeg(&white_jpeg(270, 480), &marks, 1080, 85).unwrap();
        let img = image::load_from_memory(&STANDARD.decode(out).unwrap())
            .unwrap()
            .to_rgb8();
        assert_eq!((img.width(), img.height()), (270, 480));
        let edge = img.get_pixel(160, 199);
        assert!(edge[0] > 150 && edge[1] < 130, "box edge drawn: {edge:?}");
        let inside = img.get_pixel(150, 150);
        assert!(inside[1] > 200, "box is not filled: {inside:?}");
    }

    #[test]
    fn annotate_rejects_garbage() {
        assert!(annotate_jpeg("not base64!", &[], 1080, 50).is_err());
        assert!(annotate_jpeg(&STANDARD.encode("nope"), &[], 1080, 50).is_err());
    }
}
