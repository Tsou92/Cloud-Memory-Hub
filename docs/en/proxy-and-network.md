**English** · [简体中文](../proxy-and-network.md)

# Connecting Through Proxies (Clash, Shadowrocket, NO_PROXY)

Keep your existing Clash, Shadowrocket, or other proxy configuration intact. Whether Cloud Memory Hub should connect directly or through a proxy depends on its address: LAN and Tailscale NAS instances usually connect directly, while public internet endpoints may require a proxy.

## 1. Identify Your Hub Hostname & Check Reachability

Copy the HTTPS URL from your Hub console, for example `https://hub.example.com:8443` (hostname `hub.example.com`, port `8443`). Replace `hub.example.com` below with your real hostname—never include `https://`, ports, paths, pairing links, or credentials in routing rules.

1. Confirm the Hub is running. If using Tailscale, both computers must be connected to the same tailnet.
2. Open `https://hub.example.com:8443/healthz` on the affected computer. A healthy Hub returns `{"status":"ok"}`.
3. Inspect the installer's reported **current path** and **direct path** results. If both fail, check URL, network, DNS, and TLS certificates first—do not keep generating new pairing links.

If the installer stops with `network_action_required`, a direct path succeeded while the agent's current proxy path failed. Add the exact direct rule below, then re-run the same install command.

| Check result | Next step |
| --- | --- |
| Both current and direct paths work | Keep your proxy config and reload MCP in the agent. |
| Direct works, current path fails | Add an exact `DIRECT` rule for this Hub hostname; CLI tools may also need `NO_PROXY` below. |
| Current path works, direct fails | Keep using the proxy; do not add a direct bypass for this hostname. |
| Installer works, agent still fails | The two processes may have different environments. Fully quit and restart the agent, then check proxy logs and MCP status. |

## 2. Clash / Mihomo: Add an Exact Direct Rule

Only when direct access is confirmed working, add one rule to your active config:

```yaml
rules:
  - DOMAIN,hub.example.com,DIRECT
  # Keep your remaining existing rules below
```

Place it above broad catch-all or final rules and verify rule mode is active. If using a subscription, add it via your client's local override / custom rules so updates do not erase it. Reload config and confirm the exact hostname hits `DIRECT` in connection logs. Reference: [Mihomo routing rules](https://wiki.metacubex.one/config/rules/).

## 3. Shadowrocket: Add a Direct Exception

In your active Shadowrocket config:

- Type: `DOMAIN` (exact full hostname)
- Value: your Hub hostname, e.g. `hub.example.com`
- Policy: `DIRECT`
- Place it before broader matching rules, save, apply, and reconnect.

If your Hub is only reachable via a proxy, point this rule at the verified node or policy group instead of disabling proxies globally.

## 4. Terminal Agents (Claude Code, etc.): Set `NO_PROXY`

Keep the Hub URL and local proxy URL separate (for example `http://127.0.0.1:7890` stays `http://`, never rewrite it to `https://`). The connector uses Python's standard HTTP/HTTPS proxy support. If direct access is confirmed working, run in the **same terminal** that launches the agent:

```sh
export NO_PROXY="${NO_PROXY:+$NO_PROXY,}${no_proxy:+$no_proxy,}hub.example.com"
export no_proxy="$NO_PROXY"
```

This preserves existing bypass entries and external proxies. Restart the agent afterwards. Do not set `NO_PROXY=*` or bypass all of `.ts.net`. Desktop GUI apps generally ignore terminal exports—use the proxy app rules above and restart the GUI app completely.

## 5. Verify End-to-End

Run `/mcp` in Claude Code (or check the MCP status panel in other clients) and verify tools loaded. Call `memory_status`, then save a synthetic test note and verify it appears under **History** in the console.

`ECONNRESET`, TLS errors, or stuck "connecting" states never mean a memory was saved. Never disable HTTPS certificate verification to work around routing errors. When reporting issues, share only the client name, OS, diagnostic code, and path results—never pairing links, admin passwords, `Authorization` headers, or full proxy configs.
