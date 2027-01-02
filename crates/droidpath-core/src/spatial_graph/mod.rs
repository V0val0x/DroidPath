pub mod capability;
pub mod engine;
pub mod hasher;
pub mod hazard;
pub mod models;
pub mod privacy;
pub mod seed;
pub mod skills;
pub mod telemetry;

pub use capability::{
    assess_compact_with_capability, detect_screen_taint, evaluate_capability_gate,
    infer_structural_scope, CapabilityDecision, CapabilityPolicy, CapabilityScope, DataProvenance,
    TaintAssessment,
};
pub use engine::{SpatialGraphEngine, TopologyChangedHandler};
pub use hasher::{ScreenLayoutHasher, ScreenSemanticFingerprint};
pub use hazard::{
    HazardCategory, HazardousActionAssessment, HazardousActionClassifier, ScreenContext,
};
pub use models::{
    AttributedUIAction, RankedVertexMatch, ScreenStateVertex, ScreenTransitionEdge,
    SpatialGraphSnapshot, UIActionKind, TYPED_TEXT,
};
pub use seed::{SeedGraphCatalog, SeedMergeReport};
pub use skills::{compile_trace_to_skill, ParameterizedSkill, SkillLibrary, SkillSlot, SkillStep};
pub use telemetry::{
    AgenticFeedback, AgenticFeedbackBuilder, ChangedNodeSummary, FeedbackCandidate,
    ScreenDeltaSummary,
};
