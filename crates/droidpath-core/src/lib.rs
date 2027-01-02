#![allow(clippy::result_large_err)]

pub mod adb;
pub mod bridge;
pub mod input;
pub mod manager;
pub mod mcp;
pub mod protocol;
pub mod router;
pub mod scrcpy;
pub mod shadow_dom;
pub mod spatial_graph;
pub mod timestamp;
pub mod transport;

pub use adb::{
    parse_settings_shortcut, DroidPathActionExecutor, DroidPathAdbError, DroidPathAdbRunner,
    DroidPathDevice, SettingsPanel, SettingsShortcut,
};
pub use bridge::{
    DaemonRecoveryHook, ExploreCandidate, ExploreOptions, ExploreOutcome, RouteExecuteOptions,
    ShadowGraphBridge, ShadowNavigationOutcome,
};
pub use manager::{
    DaemonDeployReport, DaemonLauncherHook, DroidPathGraphStats, DroidPathManager,
    DroidPathPersistenceCoordinator, PortForwarderHook,
};
pub use mcp::{
    parse_flow_str, parse_otlp_header_arg, parse_otlp_headers_env, render_flow_junit, resolve_flow,
    run_flow, DroidPathHttpServer, DroidPathMcpServerCore, DroidPathStdioTransport,
    DroidPathUITreeFallbackParser, FlowExpect, FlowParamDef, FlowRunReport, FlowSpec, FlowStep,
    McpContentBlock, McpJsonRpcError, McpJsonRpcRequest, McpJsonRpcResponse, McpToolAnnotations,
    McpToolDefinition, McpToolResult, OtlpAttribute, OtlpConfig, OtlpExporter, OtlpSpan,
    ResolvedFlow, StepOutcome, StepReport, ToolSchemaExporter, ToolSchemaFormat, ToolSpanRecord,
    ToolsetProfile, TraceEvent, TraceWriter,
};
pub use protocol::{
    is_text_field_class, DaemonCommand, NdjsonWireCodec, ShadowCompactNode, ShadowPatchMask,
    ShadowTreeMatchMode, ShadowUINode, WireCodec, WireCodecError, WireDiffPayload,
    WireErrorPayload, WireFindNodeResultPayload, WireHeartbeatPayload, WireHelloPayload,
    WireInputResultPayload, WireMessage, WireNodePatch, WirePongPayload, WireSecureScreenPayload,
    WireSnapshotPayload, WireVisionFramePayload,
};
pub use router::{
    AStarCostConfiguration, AStarPathfinder, AStarSearchResult, DismissCandidate,
    HazardousConfirmationRequest, MacroActionExecutor, MacroEventCallback,
    MacroExecutionConfiguration, MacroExecutionEngine, MacroExecutionEvent, MacroExecutionReport,
    MacroStepReport, PathDeviationError, UniversalDismissDetector,
};
pub use scrcpy::{
    parse_h264_sps_dimensions, ScrcpyBridge, ScrcpyJarInspection, ScrcpyMetaOption,
    ScrcpySessionInfo, ScrcpyStartConfig,
};
pub use shadow_dom::{
    BoundsRect, ResyncHandler, ShadowDOMUpdate, ShadowDomState, ShadowTreeIndex, SnapshotMetadata,
};
pub use spatial_graph::{
    AgenticFeedback, AgenticFeedbackBuilder, AttributedUIAction, ChangedNodeSummary,
    FeedbackCandidate, HazardCategory, HazardousActionAssessment, HazardousActionClassifier,
    RankedVertexMatch, ScreenDeltaSummary, ScreenLayoutHasher, ScreenSemanticFingerprint,
    ScreenStateVertex, ScreenTransitionEdge, SeedGraphCatalog, SeedMergeReport, SpatialGraphEngine,
    SpatialGraphSnapshot, TopologyChangedHandler, UIActionKind, TYPED_TEXT,
};
pub use transport::{
    consumer_url, start_relay_bridge, BeforeReconnectHook, DaemonClientError, DaemonClientMetrics,
    DaemonConnectionState, DaemonEndpointConfiguration, DaemonTcpClient, LineFramer,
    LineFramerError, RelayBridgeConfig, RelayBridgeHandle,
};
