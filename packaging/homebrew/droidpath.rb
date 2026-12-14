class Droidpath < Formula
  desc "MCP server for DroidPath Android control"
  homepage "https://github.com/V0val0x/DroidPath"
  version "2.6.0"
  license "MIT"

  # Digests come from checksums.txt of the v2.6.0 release. Update all of them
  # together with the version. See README.md in this directory.
  on_macos do
    if Hardware::CPU.arm?
      url "https://github.com/V0val0x/DroidPath/releases/download/v2.6.0/droidpath-mcp-aarch64-apple-darwin"
      sha256 "39a2e225e98111418feccabe2c2f0e33871f8cbae8389b4f207b9241645b437e"
    else
      url "https://github.com/V0val0x/DroidPath/releases/download/v2.6.0/droidpath-mcp-x86_64-apple-darwin"
      sha256 "fed054738c7bc36dceb79db6c3aa49209c8d4e7cf784ee6fcbd975ccb7fdeda4"
    end
  end

  on_linux do
    if Hardware::CPU.arm?
      url "https://github.com/V0val0x/DroidPath/releases/download/v2.6.0/droidpath-mcp-aarch64-unknown-linux-gnu"
      sha256 "ca3261bcebc0945c65e3f4215f652035b8e9811b42999898fb13cde4b7984c90"
    else
      url "https://github.com/V0val0x/DroidPath/releases/download/v2.6.0/droidpath-mcp-x86_64-unknown-linux-gnu"
      sha256 "e4e00d831c2f414420cef1cf99dff923fbe8aefdc0d9db0a3acf4baccac818d2"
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
