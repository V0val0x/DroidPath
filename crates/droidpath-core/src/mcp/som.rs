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
    let (encoded, _, _) =
        annotate_jpeg_with_grounding(data_base64, marks, device_width, quality, false)?;
    Ok(encoded)
}

/// Decodes `data_base64`, optionally supplements `existing_marks` with pixel-based
/// visual UI region marks (for `sparse_tree` Canvas/Flutter/WebView/game screens),
/// draws all numbered Set-of-Mark boxes, and re-encodes as base64 JPEG.
///
/// Returns `(annotated_jpeg_base64, combined_marks, visual_marks_added)`.
pub fn annotate_jpeg_with_grounding(
    data_base64: &str,
    existing_marks: &[Mark],
    device_width: i32,
    quality: i32,
    enable_visual_grounding: bool,
) -> Result<(String, Vec<Mark>, usize), String> {
    let bytes = STANDARD.decode(data_base64).map_err(|e| e.to_string())?;
    let mut img = image::load_from_memory_with_format(&bytes, image::ImageFormat::Jpeg)
        .map_err(|e| e.to_string())?
        .to_rgb8();

    let mut combined = existing_marks.to_vec();
    let visual_added = if enable_visual_grounding && combined.len() < MAX_MARKS {
        let visual = detect_visual_marks(&img, &combined, device_width);
        let added = visual.len();
        combined.extend(visual);
        added
    } else {
        0
    };

    let scale = f64::from(img.width()) / f64::from(device_width.max(1));
    for m in &combined {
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
    Ok((STANDARD.encode(out.into_inner()), combined, visual_added))
}

#[derive(Debug, Clone)]
struct VisualCandidate {
    rect: BoundsRect,
    score: f64,
}

/// Pure-Rust pixel-based UI region detector for `sparse_tree` screens where
/// accessibility nodes are absent or incomplete (Canvas, Flutter, WebView, games).
///
/// Uses gradient + chromatic contrast detection, separable morphological closing,
/// connected-component bounding boxes, and NMS deduplication against `existing_marks`.
pub fn detect_visual_marks(
    img: &RgbImage,
    existing_marks: &[Mark],
    device_width: i32,
) -> Vec<Mark> {
    let remaining_budget = MAX_MARKS.saturating_sub(existing_marks.len());
    if remaining_budget == 0 {
        return Vec::new();
    }
    let (w, h) = (img.width(), img.height());
    if w < 16 || h < 16 {
        return Vec::new();
    }

    let step = (w.max(h) / 240).max(1);
    let gw = (w / step) as usize;
    let gh = (h / step) as usize;
    if gw < 4 || gh < 4 {
        return Vec::new();
    }

    let total = gw * gh;
    let mut r_grid = vec![0i16; total];
    let mut g_grid = vec![0i16; total];
    let mut b_grid = vec![0i16; total];
    let mut y_grid = vec![0i16; total];

    // Box-average each `step x step` cell to suppress high-frequency wallpaper/photo
    // aliasing while preserving sharp UI icon, button, and text boundaries.
    for gy in 0..gh {
        let py0 = gy as u32 * step;
        let py1 = (py0 + step).min(h);
        for gx in 0..gw {
            let px0 = gx as u32 * step;
            let px1 = (px0 + step).min(w);
            let mut sr: u32 = 0;
            let mut sg: u32 = 0;
            let mut sb: u32 = 0;
            let mut count: u32 = 0;
            for py in py0..py1 {
                for px in px0..px1 {
                    let p = img.get_pixel(px, py).0;
                    sr += u32::from(p[0]);
                    sg += u32::from(p[1]);
                    sb += u32::from(p[2]);
                    count += 1;
                }
            }
            let r = (sr / count.max(1)) as i16;
            let g = (sg / count.max(1)) as i16;
            let b = (sb / count.max(1)) as i16;
            let idx = gy * gw + gx;
            r_grid[idx] = r;
            g_grid[idx] = g;
            b_grid[idx] = b;
            y_grid[idx] =
                ((77 * i32::from(r) + 150 * i32::from(g) + 29 * i32::from(b)) >> 8) as i16;
        }
    }

    let mut grad = vec![0u16; total];
    let mut grad_sum: u64 = 0;
    let mut hist = [0u32; 512];
    for gy in 0..gh {
        let ny = (gy + 1).min(gh - 1);
        for gx in 0..gw {
            let nx = (gx + 1).min(gw - 1);
            let idx = gy * gw + gx;
            let r_idx = gy * gw + nx;
            let b_idx = ny * gw + gx;

            let dy = (y_grid[idx] - y_grid[r_idx]).unsigned_abs()
                + (y_grid[idx] - y_grid[b_idx]).unsigned_abs();
            let dc_r = (r_grid[idx] - r_grid[r_idx])
                .unsigned_abs()
                .max((g_grid[idx] - g_grid[r_idx]).unsigned_abs())
                .max((b_grid[idx] - b_grid[r_idx]).unsigned_abs());
            let dc_b = (r_grid[idx] - r_grid[b_idx])
                .unsigned_abs()
                .max((g_grid[idx] - g_grid[b_idx]).unsigned_abs())
                .max((b_grid[idx] - b_grid[b_idx]).unsigned_abs());
            let val = dy.max(dc_r + dc_b);
            grad[idx] = val;
            grad_sum += u64::from(val);
            hist[(val as usize).min(hist.len() - 1)] += 1;
        }
    }

    let mean_grad = grad_sum as f64 / total as f64;
    // Cap edge density at ~8% of the grid so textured/photo wallpapers cannot flood
    // the edge map and merge all UI elements into a single discarded mega-component.
    let max_edge_cells = ((total as f64) * 0.08).round().max(1.0) as u32;
    let mut acc: u32 = 0;
    let mut density_thresh: u16 = 22;
    for bin in (0..hist.len()).rev() {
        acc += hist[bin];
        if acc >= max_edge_cells {
            density_thresh = (bin as u16).saturating_add(1);
            break;
        }
    }
    let threshold = ((mean_grad * 2.2).round() as u16)
        .max(density_thresh)
        .clamp(22, 220);
    let raw_edges: Vec<bool> = grad.iter().map(|&g| g >= threshold).collect();

    // Separable morphological dilation fuses letters/strokes within a button or icon.
    // On busy/textured screens, skip vertical dilation so wallpaper texture cannot
    // bridge stacked rows of icons into a single giant box.
    let busy_screen = mean_grad > 14.0;
    let rx = if busy_screen {
        1
    } else {
        (gw / 60).clamp(1, 3)
    };
    let ry = if busy_screen {
        0
    } else {
        (gh / 120).clamp(1, 2)
    };

    let mut horiz = vec![false; total];
    for gy in 0..gh {
        let row = gy * gw;
        for gx in 0..gw {
            if raw_edges[row + gx] {
                let start = gx.saturating_sub(rx);
                let end = (gx + rx).min(gw - 1);
                for x in start..=end {
                    horiz[row + x] = true;
                }
            }
        }
    }

    let mut dilated = vec![false; total];
    for gy in 0..gh {
        let start_y = gy.saturating_sub(ry);
        let end_y = (gy + ry).min(gh - 1);
        for gx in 0..gw {
            if horiz[gy * gw + gx] {
                for y in start_y..=end_y {
                    dilated[y * gw + gx] = true;
                }
            }
        }
    }

    let scale = f64::from(w) / f64::from(device_width.max(1));
    let min_box_w = ((w as i32) / 28).max(8);
    let min_box_h = ((h as i32) / 48).max(8);
    let img_area = i64::from(w) * i64::from(h);

    let mut visited = vec![false; total];
    let mut queue = std::collections::VecDeque::with_capacity(256);
    let mut candidates: Vec<VisualCandidate> = Vec::new();

    for start_idx in 0..total {
        if !dilated[start_idx] || visited[start_idx] {
            continue;
        }
        visited[start_idx] = true;
        queue.clear();
        queue.push_back(start_idx);

        let mut raw_min_gx = gw;
        let mut raw_min_gy = gh;
        let mut raw_max_gx = 0usize;
        let mut raw_max_gy = 0usize;
        let mut raw_edge_count = 0usize;
        let mut edge_strength_sum: u64 = 0;

        while let Some(curr) = queue.pop_front() {
            let cy = curr / gw;
            let cx = curr % gw;
            if raw_edges[curr] {
                raw_min_gx = raw_min_gx.min(cx);
                raw_min_gy = raw_min_gy.min(cy);
                raw_max_gx = raw_max_gx.max(cx);
                raw_max_gy = raw_max_gy.max(cy);
                raw_edge_count += 1;
                edge_strength_sum += u64::from(grad[curr]);
            }

            if cx > 0 {
                let n = curr - 1;
                if dilated[n] && !visited[n] {
                    visited[n] = true;
                    queue.push_back(n);
                }
            }
            if cx + 1 < gw {
                let n = curr + 1;
                if dilated[n] && !visited[n] {
                    visited[n] = true;
                    queue.push_back(n);
                }
            }
            if cy > 0 {
                let n = curr - gw;
                if dilated[n] && !visited[n] {
                    visited[n] = true;
                    queue.push_back(n);
                }
            }
            if cy + 1 < gh {
                let n = curr + gw;
                if dilated[n] && !visited[n] {
                    visited[n] = true;
                    queue.push_back(n);
                }
            }
        }

        if raw_edge_count < 4 {
            continue;
        }

        let x1 = (raw_min_gx as u32 * step) as i32;
        let y1 = (raw_min_gy as u32 * step) as i32;
        let x2 = (((raw_max_gx + 1) as u32 * step).min(w)) as i32;
        let y2 = (((raw_max_gy + 1) as u32 * step).min(h)) as i32;

        let bw = x2 - x1;
        let bh = y2 - y1;
        if bw < min_box_w || bh < min_box_h {
            continue;
        }
        let area = i64::from(bw) * i64::from(bh);
        if area * 100 > img_area * 65 {
            continue;
        }
        if bw > bh * 16 || bh > bw * 16 {
            continue;
        }

        let dev_rect = BoundsRect {
            min_x: (f64::from(x1) / scale).round() as i32,
            min_y: (f64::from(y1) / scale).round() as i32,
            max_x: (f64::from(x2) / scale).round() as i32,
            max_y: (f64::from(y2) / scale).round() as i32,
        };
        if dev_rect.max_x <= dev_rect.min_x || dev_rect.max_y <= dev_rect.min_y {
            continue;
        }

        if existing_marks
            .iter()
            .any(|m| rect_iou(m.rect, dev_rect) > 0.40)
        {
            continue;
        }

        let mean_edge = edge_strength_sum as f64 / raw_edge_count as f64;
        let score = mean_edge * (area as f64).ln().max(1.0);
        candidates.push(VisualCandidate {
            rect: dev_rect,
            score,
        });
    }

    // Score-ordered NMS to suppress duplicate overlapping boxes.
    candidates.sort_by(|a, b| {
        b.score
            .partial_cmp(&a.score)
            .unwrap_or(std::cmp::Ordering::Equal)
    });
    let mut kept: Vec<BoundsRect> = Vec::new();
    for cand in candidates {
        let suppressed = kept.iter().any(|&other| {
            rect_iou(other, cand.rect) > 0.45 || near_duplicate_containment(other, cand.rect)
        });
        if !suppressed {
            kept.push(cand.rect);
            if kept.len() >= remaining_budget {
                break;
            }
        }
    }

    // Reading order: top-to-bottom (bucketed rows), then left-to-right.
    let row_bucket = (device_width.max(1) / 24).max(16);
    kept.sort_by_key(|r| (r.min_y / row_bucket, r.min_x, r.min_y));

    let start_num = existing_marks.len() + 1;
    kept.into_iter()
        .enumerate()
        .map(|(i, rect)| Mark {
            mark: start_num + i,
            label: "visual_region".to_string(),
            center_x: (rect.min_x + rect.max_x) / 2,
            center_y: (rect.min_y + rect.max_y) / 2,
            rect,
        })
        .collect()
}

fn rect_iou(a: BoundsRect, b: BoundsRect) -> f64 {
    let ix1 = a.min_x.max(b.min_x);
    let iy1 = a.min_y.max(b.min_y);
    let ix2 = a.max_x.min(b.max_x);
    let iy2 = a.max_y.min(b.max_y);
    if ix2 <= ix1 || iy2 <= iy1 {
        return 0.0;
    }
    let inter = i64::from(ix2 - ix1) * i64::from(iy2 - iy1);
    let union = a.area() + b.area() - inter;
    if union <= 0 {
        0.0
    } else {
        inter as f64 / union as f64
    }
}

fn near_duplicate_containment(a: BoundsRect, b: BoundsRect) -> bool {
    let ix1 = a.min_x.max(b.min_x);
    let iy1 = a.min_y.max(b.min_y);
    let ix2 = a.max_x.min(b.max_x);
    let iy2 = a.max_y.min(b.max_y);
    if ix2 <= ix1 || iy2 <= iy1 {
        return false;
    }
    let inter = i64::from(ix2 - ix1) * i64::from(iy2 - iy1);
    let min_area = a.area().min(b.area());
    let max_area = a.area().max(b.area());
    if min_area <= 0 {
        return false;
    }
    (inter as f64 / min_area as f64) > 0.85 && (max_area as f64 / min_area as f64) < 1.6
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

    #[test]
    fn visual_grounding_detects_buttons_on_sparse_canvas_screenshot() {
        // Synthetic Flutter/Canvas-style screen (270x480 JPEG representing 1080x1920 device)
        // with two distinct solid buttons on a light background and zero accessibility nodes.
        let mut img = RgbImage::from_pixel(270, 480, Rgb([245, 245, 245]));
        // Top CTA button: image [40..230, 80..130] -> device [160..920, 320..520]
        fill(&mut img, 40, 80, 230, 130, Rgb([30, 100, 220]));
        // Bottom action button: image [60..210, 320..370] -> device [240..840, 1280..1480]
        fill(&mut img, 60, 320, 210, 370, Rgb([20, 160, 90]));

        let mut raw_jpeg = Cursor::new(Vec::new());
        JpegEncoder::new_with_quality(&mut raw_jpeg, 85)
            .encode_image(&img)
            .unwrap();
        let b64 = STANDARD.encode(raw_jpeg.into_inner());

        let (annotated, marks, visual_added) =
            annotate_jpeg_with_grounding(&b64, &[], 1080, 85, true).unwrap();
        assert_eq!(visual_added, 2, "expected 2 visual buttons, got {marks:?}");
        assert_eq!(marks.len(), 2);
        assert_eq!(marks[0].mark, 1);
        assert_eq!(marks[0].label, "visual_region");
        assert!(
            (marks[0].center_x - 540).abs() <= 40 && (marks[0].center_y - 420).abs() <= 40,
            "first button center off: {:?}",
            marks[0]
        );
        assert_eq!(marks[1].mark, 2);
        assert!(
            (marks[1].center_x - 540).abs() <= 40 && (marks[1].center_y - 1380).abs() <= 40,
            "second button center off: {:?}",
            marks[1]
        );

        let decoded = image::load_from_memory(&STANDARD.decode(annotated).unwrap())
            .unwrap()
            .to_rgb8();
        assert_eq!((decoded.width(), decoded.height()), (270, 480));
    }

    #[test]
    fn visual_grounding_deduplicates_against_existing_accessibility_marks() {
        let mut img = RgbImage::from_pixel(270, 480, Rgb([250, 250, 250]));
        fill(&mut img, 40, 80, 230, 130, Rgb([30, 100, 220]));
        fill(&mut img, 60, 320, 210, 370, Rgb([20, 160, 90]));

        let existing = clickable_marks(&[node("Play", "[160,320][920,520]", true)]);
        let visual = detect_visual_marks(&img, &existing, 1080);
        // The top button overlaps the existing accessibility mark, so only the bottom one is added.
        assert_eq!(
            visual.len(),
            1,
            "expected 1 non-overlapping mark: {visual:?}"
        );
        assert_eq!(visual[0].mark, 2);
        assert!((visual[0].center_y - 1380).abs() <= 40);
    }

    #[test]
    fn visual_grounding_returns_empty_on_blank_uniform_screen() {
        let blank = RgbImage::from_pixel(270, 480, Rgb([255, 255, 255]));
        assert!(detect_visual_marks(&blank, &[], 1080).is_empty());
    }

    #[test]
    fn visual_grounding_preserves_edge_aligned_buttons_without_clipping() {
        let mut img = RgbImage::from_pixel(270, 480, Rgb([245, 245, 245]));
        // Edge-aligned bottom-left button touching x=0 and y=479 -> device [0..400, 1680..1920].
        fill(&mut img, 0, 420, 100, 479, Rgb([40, 120, 200]));
        let marks = detect_visual_marks(&img, &[], 1080);
        assert_eq!(marks.len(), 1, "expected 1 edge-aligned mark: {marks:?}");
        assert!(
            marks[0].rect.min_x <= 8,
            "left edge should not be clipped inward: {:?}",
            marks[0].rect
        );
        assert!(
            marks[0].rect.max_y >= 1880,
            "bottom edge should not be clipped inward: {:?}",
            marks[0].rect
        );
    }

    #[test]
    fn visual_grounding_handles_textured_wallpaper_background() {
        // High-frequency textured wallpaper background (simulating real launcher photo/fabric
        // wallpaper) with two distinct high-contrast solid UI buttons.
        let mut img = RgbImage::new(270, 480);
        for y in 0..480u32 {
            for x in 0..270u32 {
                let wave = (((x + y) % 4) as u8) * 18;
                img.put_pixel(x, y, Rgb([90 + wave, 100 + wave, 120 + wave]));
            }
        }
        // Two crisp UI buttons on top of the textured background.
        fill(&mut img, 40, 100, 220, 150, Rgb([20, 25, 35]));
        fill(&mut img, 40, 320, 220, 370, Rgb([245, 245, 245]));

        let marks = detect_visual_marks(&img, &[], 1080);
        assert!(
            marks.len() >= 2,
            "textured background should not collapse buttons into a discarded mega-blob: {marks:?}"
        );
        let hits_top = marks
            .iter()
            .any(|m| (m.center_x - 520).abs() <= 120 && (m.center_y - 500).abs() <= 120);
        let hits_bottom = marks
            .iter()
            .any(|m| (m.center_x - 520).abs() <= 120 && (m.center_y - 1380).abs() <= 120);
        assert!(
            hits_top && hits_bottom,
            "expected marks covering both buttons on textured wallpaper, got {marks:?}"
        );
    }
}
