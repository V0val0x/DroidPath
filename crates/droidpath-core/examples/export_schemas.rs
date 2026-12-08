//! Regenerates the checked-in tool schema files.
//!
//! Run from the repository root after changing any tool definition:
//!
//! ```text
//! cargo run -p droidpath-core --example export_schemas
//! ```

use std::path::Path;

use droidpath_core::{ToolSchemaExporter, ToolSchemaFormat};

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let repo_root = Path::new(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .and_then(Path::parent)
        .ok_or("cannot locate repository root")?;
    let targets = [
        (
            "schemas/openai-tools.json",
            ToolSchemaFormat::OpenAi,
        ),
        (
            "schemas/anthropic-tools.json",
            ToolSchemaFormat::Anthropic,
        ),
        ("schemas/mcp-tools.json", ToolSchemaFormat::Mcp),
        (
            "packages/droidpath-cli/assets/schemas/openai-tools.json",
            ToolSchemaFormat::OpenAi,
        ),
        (
            "packages/droidpath-cli/assets/schemas/anthropic-tools.json",
            ToolSchemaFormat::Anthropic,
        ),
        (
            "packages/droidpath-cli/assets/schemas/mcp-tools.json",
            ToolSchemaFormat::Mcp,
        ),
    ];
    for (relative, format) in targets {
        let path = repo_root.join(relative);
        let mut rendered = serde_json::to_string_pretty(&ToolSchemaExporter::export(format))?;
        rendered.push('\n');
        std::fs::write(&path, rendered)?;
        println!("wrote {}", path.display());
    }
    Ok(())
}
