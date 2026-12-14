//! `natural_timing`: seeded variation of touch position, touch duration, swipe
//! path and typing pace.
//!
//! Scripted input always hits the exact centre of an element with a zero-length
//! touch, which hides bugs that real fingers find: undersized touch targets,
//! gesture handlers that need a minimum press, text watchers that only run
//! between keystrokes. This mode exercises those paths.
//!
//! It is off by default, because it makes input slower. Every run is
//! reproducible: the seed is returned with the result and can be passed back.

use crate::shadow_dom::BoundsRect;

const TAP_OFFSET_PX: (f64, f64) = (4.0, 10.0);
const TAP_DURATION_MS: (f64, f64) = (60.0, 140.0);
const KEY_DELAY_MS: (f64, f64) = (45.0, 160.0);
const WORD_BREAK_EXTRA_MS: (f64, f64) = (40.0, 160.0);
/// Longest total pause budget for one `android_type_text` call.
const TYPE_BUDGET_MS: u64 = 15_000;
/// Most separate insertions for one call; longer texts use bigger chunks.
const MAX_TYPE_CHUNKS: usize = 120;
const MAX_CURVE_PX: f64 = 60.0;

/// A varied swipe: same end points, different duration and path.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct NaturalSwipe {
    pub duration_ms: i32,
    /// Signed sideways bulge at the middle of the stroke, in pixels.
    pub curve_px: i32,
}

/// Deterministic generator behind one `natural_timing` call.
#[derive(Debug, Clone)]
pub struct NaturalTiming {
    seed: u64,
    state: u64,
}

impl NaturalTiming {
    /// Uses `seed` when given, otherwise picks a random 32-bit one (small
    /// enough to survive JSON number handling in every client).
    pub fn new(seed: Option<u64>) -> Self {
        let seed = seed.unwrap_or_else(|| u64::from(rand::random::<u32>()));
        Self { seed, state: seed }
    }

    pub fn seed(&self) -> u64 {
        self.seed
    }

    // SplitMix64: tiny, and its sequence is fixed, unlike `StdRng`, whose
    // algorithm may change between `rand` releases and break saved seeds.
    fn next_unit(&mut self) -> f64 {
        self.state = self.state.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let mut z = self.state;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        z ^= z >> 31;
        (z >> 11) as f64 / (1u64 << 53) as f64
    }

    fn range(&mut self, (low, high): (f64, f64)) -> f64 {
        low + (high - low) * self.next_unit()
    }

    /// Moves `(x, y)` by 4-10 px in a random direction and clamps the result
    /// strictly inside `bounds`. Without bounds the point is left alone, since
    /// there is nothing to keep it inside of.
    pub fn tap_point(&mut self, x: i32, y: i32, bounds: Option<BoundsRect>) -> (i32, i32) {
        let angle = self.range((0.0, std::f64::consts::TAU));
        let radius = self.range(TAP_OFFSET_PX);
        let Some(b) = bounds else {
            return (x, y);
        };
        let nx = (f64::from(x) + radius * angle.cos()).round() as i32;
        let ny = (f64::from(y) + radius * angle.sin()).round() as i32;
        (
            clamp_inside(nx, b.min_x, b.max_x),
            clamp_inside(ny, b.min_y, b.max_y),
        )
    }

    /// Touch-down time, far below Android's long-press threshold (400 ms).
    pub fn tap_duration_ms(&mut self) -> u32 {
        self.range(TAP_DURATION_MS).round() as u32
    }

    /// Varies the duration by +/-15 % and bends the path by 2-6 % of its length.
    pub fn swipe(&mut self, from: (i32, i32), to: (i32, i32), base_ms: i32) -> NaturalSwipe {
        let duration = f64::from(base_ms) * self.range((0.85, 1.15));
        let length = f64::from(to.0 - from.0).hypot(f64::from(to.1 - from.1));
        let bulge = (length * self.range((0.02, 0.06))).min(MAX_CURVE_PX);
        let sign = if self.next_unit() < 0.5 { -1.0 } else { 1.0 };
        NaturalSwipe {
            duration_ms: (duration.round() as i32).clamp(50, 5000),
            curve_px: (bulge * sign).round() as i32,
        }
    }

    /// Splits `text` into insertions, each with the pause that follows it.
    pub fn typing_plan(&mut self, text: &str) -> Vec<(String, u64)> {
        let chars: Vec<char> = text.chars().collect();
        let chunk = chars.len().div_ceil(MAX_TYPE_CHUNKS).max(1);
        let mut plan: Vec<(String, u64)> = chars
            .chunks(chunk)
            .map(|part| {
                let mut delay = self.range(KEY_DELAY_MS);
                if part.last().is_some_and(|c| !c.is_alphanumeric()) {
                    delay += self.range(WORD_BREAK_EXTRA_MS);
                }
                (part.iter().collect(), delay.round() as u64)
            })
            .collect();
        // Nothing follows the last insertion, so there is nothing to wait for.
        if let Some(last) = plan.last_mut() {
            last.1 = 0;
        }
        let total: u64 = plan.iter().map(|(_, delay)| delay).sum();
        if total > TYPE_BUDGET_MS {
            for (_, delay) in &mut plan {
                *delay = *delay * TYPE_BUDGET_MS / total;
            }
        }
        plan
    }
}

/// Right and bottom edges are exclusive in Android bounds.
fn clamp_inside(value: i32, min: i32, max: i32) -> i32 {
    value.clamp(min, (max - 1).max(min))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn rect(min_x: i32, min_y: i32, max_x: i32, max_y: i32) -> BoundsRect {
        BoundsRect {
            min_x,
            min_y,
            max_x,
            max_y,
        }
    }

    #[test]
    fn tap_point_never_leaves_the_bounding_box() {
        for seed in 0..5_000 {
            let mut t = NaturalTiming::new(Some(seed));
            for b in [
                rect(0, 0, 1, 1),
                rect(10, 10, 14, 13),
                rect(100, 200, 148, 248),
                rect(0, 100, 1080, 220),
            ] {
                let (cx, cy) = ((b.min_x + b.max_x) / 2, (b.min_y + b.max_y) / 2);
                let (x, y) = t.tap_point(cx, cy, Some(b));
                assert!((b.min_x..b.max_x).contains(&x), "seed {seed}: x={x} {b:?}");
                assert!((b.min_y..b.max_y).contains(&y), "seed {seed}: y={y} {b:?}");
            }
        }
    }

    #[test]
    fn tap_point_moves_4_to_10_px_when_there_is_room() {
        for seed in 0..1_000 {
            let (x, y) =
                NaturalTiming::new(Some(seed)).tap_point(500, 500, Some(rect(0, 0, 1000, 1000)));
            let moved = f64::from(x - 500).hypot(f64::from(y - 500));
            assert!((3.0..=11.0).contains(&moved), "seed {seed}: {moved}");
        }
    }

    #[test]
    fn tap_point_without_bounds_is_unchanged() {
        assert_eq!(NaturalTiming::new(Some(1)).tap_point(7, 9, None), (7, 9));
    }

    #[test]
    fn same_seed_gives_the_same_plan() {
        let run = |seed| {
            let mut t = NaturalTiming::new(Some(seed));
            (
                t.tap_point(50, 50, Some(rect(0, 0, 100, 100))),
                t.tap_duration_ms(),
                t.swipe((0, 0), (0, 1000), 300),
                t.typing_plan("hello world"),
            )
        };
        assert_eq!(run(42), run(42));
        assert_ne!(run(42), run(43));
    }

    #[test]
    fn swipe_and_tap_durations_stay_in_range() {
        for seed in 0..1_000 {
            let mut t = NaturalTiming::new(Some(seed));
            assert!((60..=140).contains(&t.tap_duration_ms()));
            let s = t.swipe((540, 1900), (540, 400), 300);
            assert!((255..=345).contains(&s.duration_ms));
            assert!((30..=60).contains(&s.curve_px.abs()));
        }
    }

    #[test]
    fn typing_plan_keeps_the_text_and_the_time_budget() {
        for text in ["a", "Привет, мир!", &"long text ".repeat(100)] {
            let plan = NaturalTiming::new(Some(3)).typing_plan(text);
            let joined: String = plan.iter().map(|(part, _)| part.as_str()).collect();
            assert_eq!(joined, text);
            assert!(plan.len() <= MAX_TYPE_CHUNKS);
            assert!(plan.iter().map(|(_, d)| d).sum::<u64>() <= TYPE_BUDGET_MS);
            assert_eq!(plan.last().map(|(_, d)| *d), Some(0));
        }
    }
}
