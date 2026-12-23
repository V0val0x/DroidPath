//! Makes sure that a tap goes to where its target is, not to where it was.
//!
//! A tree read during an animation holds positions that are already out of date
//! when the touch arrives: the tap then opens the neighbouring row, or only stops
//! the scroll. Before a tap the target is therefore looked up again in a fresh
//! tree, and it has to stay in one place for `QUIET`.

use std::collections::VecDeque;
use std::future::Future;
use std::sync::Arc;
use std::time::{Duration, Instant};

use crate::protocol::ShadowUINode;
use crate::shadow_dom::{BoundsRect, ShadowDomState, ShadowTreeIndex};

use super::executor::MacroActionExecutor;

/// How long the target or the whole screen must not have changed.
const QUIET: Duration = Duration::from_millis(250);
/// The same for a nearly empty tree: a page that is still loading.
const QUIET_SPARSE: Duration = Duration::from_millis(1000);
/// Pause between two reads. A motion that has just begun shows only in the second one.
const POLL: Duration = Duration::from_millis(80);
const TARGET_LIMIT: Duration = Duration::from_millis(2500);
const SCREEN_LIMIT: Duration = Duration::from_millis(800);
const SPARSE_LIMIT: Duration = Duration::from_millis(1500);
/// Reads whose common area must hold the tap point of a target that never rests.
const RECENT_READS: usize = 5;

pub const STILL_MOVING: &str =
    "The target is still moving on the screen, so nothing was tapped. Wait for the animation to end and try again.";

#[derive(Debug, Clone, PartialEq)]
pub enum Steady<T> {
    /// The target as it is in the newest tree, at rest.
    Found(T),
    /// The screen is quiet and the target is not on it.
    Gone,
    /// The target did not come to rest in time. Do not tap.
    Moving,
    /// No live connection can deliver a fresh tree.
    Unverified,
}

/// Something with a place on the screen.
pub trait Placed {
    fn bounds(&self) -> &str;
}

impl Placed for ShadowUINode {
    fn bounds(&self) -> &str {
        &self.bounds
    }
}

impl Placed for crate::protocol::ShadowCompactNode {
    fn bounds(&self) -> &str {
        &self.bounds
    }
}

impl<A, N: Placed> Placed for (A, N) {
    fn bounds(&self) -> &str {
        self.1.bounds()
    }
}

/// Looks the target up in fresh trees until it is at rest. `locate` finds it by
/// identity (label, resource id), never by position.
///
/// On a quiet screen this costs two tree reads and `POLL` between them.
pub async fn wait_for_steady_target<T, F, Fut>(
    dom: &ShadowDomState,
    executor: &dyn MacroActionExecutor,
    serial: &str,
    mut locate: F,
) -> Steady<T>
where
    T: Placed,
    F: FnMut(Arc<ShadowTreeIndex>) -> Fut,
    Fut: Future<Output = Option<T>>,
{
    let started = Instant::now();
    let mut place: Option<(String, Instant)> = None;
    let mut recent: VecDeque<BoundsRect> = VecDeque::new();
    let mut verified = false;
    loop {
        let Some(current) = dom.current_index().await else {
            return Steady::Unverified;
        };
        if !executor.request_fresh_tree(serial).await {
            return Steady::Unverified;
        }
        let left = TARGET_LIMIT.saturating_sub(started.elapsed());
        let fresh = dom
            .wait_for_snapshot_after(current.seq, left.as_secs_f64().clamp(0.1, 1.5))
            .await;
        let late = started.elapsed() >= TARGET_LIMIT;
        // Between two windows an app has no root, which looks like a protected screen.
        if let Some(fresh) = fresh {
            verified = true;
            if !dom.is_secure_screen_active().await {
                let screen_at_rest = is_at_rest(dom).await;
                let Some(target) = locate(fresh).await else {
                    if screen_at_rest || late {
                        return Steady::Gone;
                    }
                    place = None;
                    recent.clear();
                    tokio::time::sleep(POLL).await;
                    continue;
                };
                let since = match &place {
                    Some((bounds, since)) if bounds == target.bounds() => *since,
                    _ => {
                        let now = Instant::now();
                        place = Some((target.bounds().to_string(), now));
                        now
                    }
                };
                let rested = since.elapsed();
                if rested >= QUIET || (screen_at_rest && rested >= POLL) {
                    return Steady::Found(target);
                }
                if let Some(rect) = ShadowTreeIndex::parse_bounds_rect(target.bounds()) {
                    recent.push_back(rect);
                    if recent.len() > RECENT_READS {
                        recent.pop_front();
                    }
                }
                // A pulsing button never rests, but its middle stays on it.
                if started.elapsed() >= TARGET_LIMIT.mul_f32(0.8) && middle_is_shared(&recent) {
                    return Steady::Found(target);
                }
            }
        }
        if started.elapsed() >= TARGET_LIMIT {
            return if verified {
                Steady::Moving
            } else {
                Steady::Unverified
            };
        }
        tokio::time::sleep(POLL).await;
    }
}

/// Reads the screen until it has been quiet for a moment, with a limit for
/// screens that never are. A search on a half-loaded page finds the wrong things.
pub async fn wait_for_quiet_screen(
    dom: &ShadowDomState,
    executor: &dyn MacroActionExecutor,
    serial: &str,
) {
    let started = Instant::now();
    while let Some(current) = dom.current_index().await {
        if !executor.request_fresh_tree(serial).await {
            return;
        }
        let _ = dom.wait_for_snapshot_after(current.seq, 1.5).await;
        let limit = if dom.is_sparse().await {
            SPARSE_LIMIT
        } else {
            SCREEN_LIMIT
        };
        if is_at_rest(dom).await || started.elapsed() >= limit {
            return;
        }
        tokio::time::sleep(POLL).await;
    }
}

async fn is_at_rest(dom: &ShadowDomState) -> bool {
    let quiet = if dom.is_sparse().await {
        QUIET_SPARSE
    } else {
        QUIET
    };
    dom.unchanged_for().await >= quiet
}

fn middle_is_shared(recent: &VecDeque<BoundsRect>) -> bool {
    let Some(last) = recent.back().filter(|_| recent.len() == RECENT_READS) else {
        return false;
    };
    let (x, y) = ((last.min_x + last.max_x) / 2, (last.min_y + last.max_y) / 2);
    recent
        .iter()
        .all(|r| (r.min_x..r.max_x).contains(&x) && (r.min_y..r.max_y).contains(&y))
}
