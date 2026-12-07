use droidpath_relay::{start, RelayConfig};

fn usage() -> &'static str {
    "droidpath-relay — WebSocket relay for DroidPath devices behind NAT

USAGE:
  droidpath-relay --device-token <secret> --client-token <secret> [OPTIONS]

OPTIONS:
  --bind <addr>            Listen address (default: 0.0.0.0:8787; or DROIDPATH_RELAY_BIND)
  --device-token <secret>  Token Android daemons present (or DROIDPATH_RELAY_DEVICE_TOKEN)
  --client-token <secret>  Token MCP clients present (or DROIDPATH_RELAY_CLIENT_TOKEN)
  -v, --version            Print version
  -h, --help               Show this help

Tokens must differ; shared-secret tokens need at least 16 characters. Device
`ed25519:<hex-public-key>` auth is optional. Terminate TLS in
front of the relay (Caddy, nginx, a load balancer) and give clients the wss:// URL.
"
}

fn value_after(args: &[String], index: usize, flag: &str) -> Result<String, String> {
    args.get(index + 1)
        .map(|value| value.trim().to_string())
        .filter(|value| !value.is_empty())
        .ok_or_else(|| format!("missing value for {flag}"))
}

fn parse(args: &[String]) -> Result<(String, RelayConfig), String> {
    let mut bind = std::env::var("DROIDPATH_RELAY_BIND")
        .ok()
        .map(|value| value.trim().to_string())
        .filter(|value| !value.is_empty())
        .unwrap_or_else(|| "0.0.0.0:8787".to_string());
    let mut device_token = std::env::var("DROIDPATH_RELAY_DEVICE_TOKEN").unwrap_or_default();
    let mut client_token = std::env::var("DROIDPATH_RELAY_CLIENT_TOKEN").unwrap_or_default();

    let mut i = 1;
    while i < args.len() {
        match args[i].as_str() {
            "--bind" => {
                bind = value_after(args, i, "--bind")?;
                i += 1;
            }
            "--device-token" => {
                device_token = value_after(args, i, "--device-token")?;
                i += 1;
            }
            "--client-token" => {
                client_token = value_after(args, i, "--client-token")?;
                i += 1;
            }
            other => return Err(format!("unknown argument: {other}")),
        }
        i += 1;
    }

    Ok((
        bind.clone(),
        RelayConfig {
            bind,
            device_token,
            client_token,
        },
    ))
}

#[tokio::main]
async fn main() -> std::process::ExitCode {
    let args: Vec<String> = std::env::args().collect();
    if args.iter().any(|arg| arg == "-h" || arg == "--help") {
        print!("{}", usage());
        return std::process::ExitCode::SUCCESS;
    }
    if args.iter().any(|arg| arg == "-v" || arg == "--version") {
        println!("droidpath-relay {}", env!("CARGO_PKG_VERSION"));
        return std::process::ExitCode::SUCCESS;
    }

    let (_bind, config) = match parse(&args) {
        Ok(parsed) => parsed,
        Err(err) => {
            eprintln!("{err}");
            eprint!("{}", usage());
            return std::process::ExitCode::from(2);
        }
    };
    if let Err(err) = config.validate() {
        eprintln!("{err}");
        return std::process::ExitCode::from(2);
    }

    match start(config).await {
        Ok(handle) => {
            eprintln!("droidpath-relay listening on ws://{}", handle.addr);
            if let Err(err) = tokio::signal::ctrl_c().await {
                eprintln!("signal error: {err}");
            }
            handle.stop().await;
            std::process::ExitCode::SUCCESS
        }
        Err(err) => {
            eprintln!("{err}");
            std::process::ExitCode::FAILURE
        }
    }
}
