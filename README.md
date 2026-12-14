# surge-rules

Personal Surge rule sets. Each category merges upstream lists with my
own custom rules and is rebuilt daily by GitHub Actions; Surge only
ever references the generated files on the `release` branch.

## Use in Surge

```
RULE-SET,https://raw.githubusercontent.com/EnginxProj/surge-rules/release/apple.list,DIRECT,update-interval=86400
```

The policy (`DIRECT` above) is chosen in Surge; generated lists
contain no policy.

## Categories

| Category | Upstream | Custom |
|---|---|---|
| `apple` | blackmatrix7 `Apple_All.list` + `Apple_Domain.list`, Sukka `apple_services.conf` | `custom/apple.list` |

## How it works

- `config.yaml` declares each category: upstream URLs + custom file.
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
