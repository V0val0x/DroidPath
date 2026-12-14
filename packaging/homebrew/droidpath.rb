class Droidpath < Formula
  desc "MCP server for DroidPath Android control"
  homepage "https://github.com/V0val0x/DroidPath"
  version "2.6.0"
  license "MIT"

  # 2.6.0 has not been released yet. Every digest below is a deliberate
  # placeholder, so brew fails closed instead of installing an unchecked
  # binary. Replace each one with the matching line from the release
  # checksums.txt. See README.md in this directory.
  on_macos do
    if Hardware::CPU.arm?
      url "https://github.com/V0val0x/DroidPath/releases/download/v2.6.0/droidpath-mcp-aarch64-apple-darwin"
      sha256 "REPLACE_WITH_SHA256_FROM_checksums.txt"
    else
      url "https://github.com/V0val0x/DroidPath/releases/download/v2.6.0/droidpath-mcp-x86_64-apple-darwin"
      sha256 "REPLACE_WITH_SHA256_FROM_checksums.txt"
    end
  end

  on_linux do
    if Hardware::CPU.arm?
      url "https://github.com/V0val0x/DroidPath/releases/download/v2.6.0/droidpath-mcp-aarch64-unknown-linux-gnu"
      sha256 "REPLACE_WITH_SHA256_FROM_checksums.txt"
    else
      url "https://github.com/V0val0x/DroidPath/releases/download/v2.6.0/droidpath-mcp-x86_64-unknown-linux-gnu"
      sha256 "REPLACE_WITH_SHA256_FROM_checksums.txt"
    end
  end

  def install
    binary = Dir["droidpath-mcp*"].first
    odie "droidpath-mcp asset not found in the download" if binary.nil?
    bin.install binary => "droidpath-mcp"
  end

  test do
    assert_match "droidpath", shell_output("#{bin}/droidpath-mcp --help 2>&1", 0)
  end
end
