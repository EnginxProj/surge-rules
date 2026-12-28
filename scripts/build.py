#!/usr/bin/env python3
"""Merge upstream Surge rule lists with custom rules, per category.

Reads config.yaml, for each category:
  - downloads every upstream list
  - merges with the custom file (lines prefixed with ! remove a rule)
  - normalizes to "TYPE,value" (any trailing policy is dropped,
    because the policy is assigned in Surge's RULE-SET line)
  - deduplicates, sorts, validates
  - writes dist/<category>.list with a provenance header

Fails loudly (non-zero exit, nothing published) if an upstream cannot
be fetched, a line is malformed, or a category shrinks by more than
SHRINK_LIMIT compared with the previously published file passed via
--previous-dir (when given).
"""

import argparse
import datetime
import ipaddress
import pathlib
import re
import sys
import time
import urllib.error
import urllib.request

import yaml

SHRINK_LIMIT = 0.20
DOMAIN_TYPES = {"DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD", "DOMAIN-WILDCARD"}
ALLOWED_TYPES = {
    "DOMAIN",
    "DOMAIN-SUFFIX",
    "DOMAIN-KEYWORD",
    "DOMAIN-WILDCARD",
    "IP-CIDR",
    "IP-CIDR6",
    "IP-ASN",
    "GEOIP",
    "USER-AGENT",
    "URL-REGEX",
    "PROCESS-NAME",
    "DEST-PORT",
}
DOMAIN_RE = re.compile(
    r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+"
    r"([a-z]{2,}|xn--[a-z0-9-]+)$"
)
# A DOMAIN-SUFFIX may also be a bare TLD (e.g. "cn", "alibaba" from
# geosite lists), matching every domain under that TLD.
SUFFIX_RE = re.compile(
    r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)*"
    r"([a-z]{2,}|xn--[a-z0-9-]+)$"
)


def normalize(line, source):
    """Return a normalized 'TYPE,value' rule, or None for blank/comment."""
    line = line.strip()
    if not line or line.startswith("#") or line.startswith("//"):
        return None
    # DOMAIN-SET style lines: ".example.com" is a suffix match,
    # a bare "example.com" is an exact match.
    if "," not in line:
        if line.startswith("."):
            value = line[1:].lower()
            if not SUFFIX_RE.match(value):
                raise ValueError(f"{source}: invalid domain: {line!r}")
            return f"DOMAIN-SUFFIX,{value}"
        value = line.lower()
        if not DOMAIN_RE.match(value):
            raise ValueError(f"{source}: invalid domain: {line!r}")
        return f"DOMAIN,{value}"
    # Logical OR of IP-ASN rules (SynlenceLab Surge format) expands
    # to individual IP-ASN rules, equivalent inside a RULE-SET.
    if line.upper().startswith("OR,"):
        asns = re.findall(r"IP-ASN,(\d+)", line, re.I)
        if asns and len(asns) == line.upper().count("IP-ASN"):
            return "\n".join(f"IP-ASN,{a}" for a in asns)
        raise ValueError(f"{source}: unsupported logical rule: {line!r}")
    parts = [p.strip() for p in line.split(",")]
    if len(parts) < 2:
        raise ValueError(f"{source}: malformed line: {line!r}")
    rtype, value = parts[0].upper(), parts[1].lower()
    # parts[2:] would be a policy / options; dropped on purpose.
    if rtype not in ALLOWED_TYPES:
        raise ValueError(f"{source}: unknown rule type: {line!r}")
    if rtype == "DOMAIN" and not DOMAIN_RE.match(value):
        raise ValueError(f"{source}: invalid domain: {line!r}")
    if rtype == "DOMAIN-SUFFIX" and not SUFFIX_RE.match(value):
        raise ValueError(f"{source}: invalid domain: {line!r}")
    if not value:
        raise ValueError(f"{source}: empty value: {line!r}")
    if rtype in ("URL-REGEX", "USER-AGENT", "PROCESS-NAME"):
        # Values may contain commas (regex quantifiers) and case
        # matters; keep everything after the first comma verbatim.
        return f"{rtype},{line.split(',', 1)[1].strip()}"
    if rtype in ("IP-CIDR", "IP-CIDR6"):
        # Validate the network and always emit no-resolve, so Surge
        # never triggers a DNS lookup just to test an IP rule.
        ipaddress.ip_network(value, strict=False)
        return f"{rtype},{value},no-resolve"
    return f"{rtype},{value}"


def fetch(url):
    # Retry transient failures (network errors, HTTP 5xx/429) up to 3
    # attempts total; other HTTP errors fail immediately.
    delays = [5, 15]
    for attempt in range(3):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": "surge-rules-build"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                return resp.read().decode("utf-8", errors="strict")
        except urllib.error.HTTPError as e:
            if e.code != 429 and e.code < 500:
                raise
            last = e
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = e
        if attempt < len(delays):
            print(f"fetch retry {attempt + 1}/2 for {url}: {last}",
                  file=sys.stderr)
            time.sleep(delays[attempt])
    raise last


def parse(text, source):
    rules = set()
    for raw in text.splitlines():
        rule = normalize(raw, source)
        if rule:
            rules.update(rule.split("\n"))
    return rules


def build_category(name, spec, root):
    rules = set()
    sources = []
    for url in spec.get("upstream", []):
        got = parse(fetch(url), url)
        if not got:
            raise ValueError(f"{name}: upstream returned no rules: {url}")
        sources.append((url, len(got)))
        rules |= got

    custom_path = root / spec["custom"]
    additions, removals = set(), set()
    for raw in custom_path.read_text(encoding="utf-8").splitlines():
        stripped = raw.strip()
        if stripped.startswith("!"):
            rule = normalize(stripped[1:], str(custom_path))
            if rule:
                removals.add(rule)
        else:
            rule = normalize(raw, str(custom_path))
            if rule:
                additions.add(rule)
    rules |= additions
    dropped = 0
    if spec.get("domain_only"):
        kept = {r for r in rules if r.split(",", 1)[0] in DOMAIN_TYPES}
        dropped = len(rules) - len(kept)
        rules = kept
    if spec.get("ip_only"):
        kept = {r for r in rules
                if r.split(",", 1)[0] in ("IP-CIDR", "IP-CIDR6")}
        dropped = len(rules) - len(kept)
        # Collapse overlapping/adjacent networks: upstream lists often
        # enumerate hundreds of subnets of a few big blocks.
        collapsed = set()
        for version, rtype in ((4, "IP-CIDR"), (6, "IP-CIDR6")):
            nets = [ipaddress.ip_network(r.split(",", 2)[1])
                    for r in kept if r.startswith(rtype + ",")]
            collapsed |= {f"{rtype},{n},no-resolve"
                          for n in ipaddress.collapse_addresses(nets)}
        rules = collapsed
    missing = removals - rules
    if missing:
        print(f"warning: {name}: exclusions not present upstream: "
              f"{sorted(missing)}", file=sys.stderr)
    rules -= removals
    return sorted(rules), sources, len(additions), len(removals), dropped


def count_previous(path):
    if not path or not path.exists():
        return None
    return sum(
        1 for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--out", default="dist")
    ap.add_argument("--previous-dir", default=None,
                    help="dir with currently published lists, for shrink guard")
    args = ap.parse_args()
    root = pathlib.Path(args.root)
    out = root / args.out
    out.mkdir(parents=True, exist_ok=True)
    config = yaml.safe_load((root / "config.yaml").read_text(encoding="utf-8"))

    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    for name, spec in config.items():
        rules, sources, n_add, n_del, n_drop = build_category(name, spec, root)
        prev = count_previous(
            pathlib.Path(args.previous_dir) / f"{name}.list"
            if args.previous_dir else None
        )
        if prev and len(rules) < prev * (1 - SHRINK_LIMIT):
            raise SystemExit(
                f"{name}: shrank from {prev} to {len(rules)} rules "
                f"(> {SHRINK_LIMIT:.0%}); refusing to publish"
            )
        header = [
            f"# {name} rule set for Surge (RULE-SET, no policy embedded)",
            f"# Generated {now} by scripts/build.py - do not edit by hand",
            f"# Rules: {len(rules)} "
            f"(custom +{n_add}, exclusions -{n_del}, filtered out {n_drop})",
        ]
        header += [f"# Upstream ({count}): {url}" for url, count in sources]
        (out / f"{name}.list").write_text(
            "\n".join(header + rules) + "\n", encoding="utf-8"
        )
        print(f"{name}: {len(rules)} rules "
              f"(custom +{n_add}, exclusions -{n_del}, "
              f"filtered out {n_drop})")


if __name__ == "__main__":
    main()
