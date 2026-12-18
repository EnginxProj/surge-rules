# surge-rules

Personal Surge rule sets. Each category merges upstream lists with my
own custom rules and is rebuilt daily by GitHub Actions; Surge only
ever references the generated files on the `release` branch.

Categories are named by content/source, not by policy: the policy
(`DIRECT` below) is chosen in Surge; generated lists contain no policy.

## Use in Surge

Order matters. `lan` first so LAN/Tailscale traffic never enters the
proxy; existing proxy rules (e.g. Google) must stay above
`geosite-cn`, which contains some Google/Apple service domains that
would otherwise go direct.

```
RULE-SET,https://raw.githubusercontent.com/EnginxProj/surge-rules/release/lan.list,DIRECT,update-interval=86400
RULE-SET,https://raw.githubusercontent.com/EnginxProj/surge-rules/release/cn-leaks.list,DIRECT,update-interval=86400
RULE-SET,https://raw.githubusercontent.com/EnginxProj/surge-rules/release/apple.list,DIRECT,update-interval=86400
RULE-SET,https://raw.githubusercontent.com/EnginxProj/surge-rules/release/apple-ip.list,DIRECT,update-interval=86400
RULE-SET,https://raw.githubusercontent.com/EnginxProj/surge-rules/release/muse.list,<proxy policy group>,update-interval=86400
RULE-SET,https://raw.githubusercontent.com/EnginxProj/surge-rules/release/telegram.list,<proxy policy group>,update-interval=86400
RULE-SET,https://raw.githubusercontent.com/EnginxProj/surge-rules/release/google.list,<proxy policy group>,update-interval=86400
# optional, broad GCP ranges: RULE-SET,https://raw.githubusercontent.com/EnginxProj/surge-rules/release/google-ip.list,<proxy policy group>,update-interval=86400
RULE-SET,https://raw.githubusercontent.com/EnginxProj/surge-rules/release/microsoft.list,<proxy policy group>,update-interval=86400
RULE-SET,https://raw.githubusercontent.com/EnginxProj/surge-rules/release/openai.list,<proxy policy group>,update-interval=86400
RULE-SET,https://raw.githubusercontent.com/EnginxProj/surge-rules/release/claude.list,<proxy policy group>,update-interval=86400
RULE-SET,https://raw.githubusercontent.com/EnginxProj/surge-rules/release/xai.list,<proxy policy group>,update-interval=86400
# other existing proxy rules go here
RULE-SET,https://raw.githubusercontent.com/EnginxProj/surge-rules/release/geosite-cn.list,DIRECT,update-interval=86400
RULE-SET,https://raw.githubusercontent.com/EnginxProj/surge-rules/release/geoip-cn.list,DIRECT,update-interval=86400
FINAL,<proxy policy group>
```

## Categories

| Category | Contents | Upstream | Custom |
|---|---|---|---|
| `lan` | LAN/private ranges, reverse DNS, router admin domains, Tailscale (`ts.net`, `100.64.0.0/10`) | blackmatrix7 `Lan.list` | `custom/lan.list` |
| `cn-leaks` | Mainland domains caught leaking to the proxy by the sing-box CN-reject log; manual only, no upstream | — | `custom/cn-leaks.list` |
| `apple` | Apple domains, domain rules only | blackmatrix7 `Apple_All.list` + `Apple_Domain.list`, Sukka `apple_services.conf` | `custom/apple.list` |
| `apple-ip` | Apple IP ranges extracted from the apple upstreams, `no-resolve` | same as `apple` | `custom/apple-ip.list` |
| `geosite-cn` | Mainland domains (Loyalsoldier data, same family as the sing-box server-side reject list) | Sleepstars `direct.sleepstars.de/geosite/CN` | `custom/geosite-cn.list` |
| `geoip-cn` | Mainland IP ranges, `no-resolve` | Sleepstars `direct.sleepstars.de/geoip/CN`, Sukka `china_ip.conf` | `custom/geoip-cn.list` |
| `openai` | OpenAI / ChatGPT / Sora domains; point at a proxy policy | Sleepstars `geosite/OPENAI` | `custom/openai.list` |
| `claude` | Claude / Anthropic domains; point at a proxy policy | SynlenceLab `SynlenceRule` Claude (Surge), Sleepstars `geosite/ANTHROPIC` | `custom/claude.list` |
| `xai` | xAI / Grok domains; point at a proxy policy | Sleepstars `geosite/XAI` | `custom/xai.list` |
| `microsoft` | Microsoft full suite incl. GitHub; point at a proxy policy | SynlenceLab `SynlenceRule` Microsoft (Surge), Sleepstars `geosite/MICROSOFT` | `custom/microsoft.list` |
| `google-ip` | Google IP ranges incl. GCP (broad: third-party sites on GCP match too); `no-resolve`, place deliberately | Sleepstars `geoip/GOOGLE` | `custom/google-ip.list` |
| `google` | Google full suite incl. YouTube core domains; must precede `geosite-cn`; point at a proxy policy | SynlenceLab `SynlenceRule` Google (Surge), blackmatrix7 `Google.list`, Sleepstars `geosite/GOOGLE` | `custom/google.list` |
| `telegram` | Telegram domains, DC IP ranges (clients connect by IP) and process names; point at a proxy policy | SynlenceLab `SynlenceRule` Telegram (Surge), Sukka `telegram.conf` (domain + IP) | `custom/telegram.list` |
| `muse` | Meta Muse AI domains (app, cloud VM infra, privacy gateway) plus Meta account/social dependencies; point at a proxy policy | juner922 `muse-loon-rules` `MuseAI.list`, VPSDance `ai-proxy-rules` `meta-ai.list` | `custom/muse.list` |

## How it works

- `config.yaml` declares each category: upstream URLs + custom file,
  plus optional `domain_only` / `ip_only` filters.
- `custom/<category>.list` holds my additions, one Surge rule per
  line without a policy. Prefix a rule with `!` to remove a rule that
  comes from an upstream list.
- `scripts/build.py` downloads upstreams, merges, normalizes,
  deduplicates, sorts and validates. It refuses to publish if an
  upstream is unreachable, a line is malformed, or a category shrinks
  by more than 20% versus the published version.
- `.github/workflows/build.yml` runs daily (06:30 Asia/Shanghai), on
  pushes to `config.yaml` / `custom/` / `scripts/`, and on demand.
  Results are force-pushed to the `release` branch, which contains
  only the generated `<category>.list` files.

## Add a category

1. Add a block to `config.yaml`.
2. Create `custom/<category>.list` (may be just comments).
3. Push. The next build publishes `<category>.list` on `release`.
