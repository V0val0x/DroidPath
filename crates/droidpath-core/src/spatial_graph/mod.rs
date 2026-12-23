pub mod engine;
pub mod hasher;
pub mod hazard;
pub mod models;
pub mod seed;
pub mod telemetry;

pub use engine::{SpatialGraphEngine, TopologyChangedHandler};
pub use hasher::{ScreenLayoutHasher, ScreenSemanticFingerprint};
pub use hazard::{
    HazardCategory, HazardousActionAssessment, HazardousActionClassifier, ScreenContext,
};
pub use models::{
    AttributedUIAction, RankedVertexMatch, ScreenStateVertex, ScreenTransitionEdge,
    SpatialGraphSnapshot, UIActionKind,
};
pub use seed::{SeedGraphCatalog, SeedMergeReport};
pub use telemetry::{
    AgenticFeedback, AgenticFeedbackBuilder, ChangedNodeSummary, FeedbackCandidate,
    ScreenDeltaSummary,
};
