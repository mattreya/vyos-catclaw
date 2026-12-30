"""VyOS Mode gate, privilege mapping, protected targets and forbidden-command guard for CatClaw-VyOS."""
from __future__ import annotations
import re

READ_ONLY, APPROVER, REFUSED = "read-only", "approver", "refused"

# Destructive / host-level commands that CatClaw-VyOS NEVER runs or proposes.
_FORBIDDEN = re.compile(
    r"^\s*(reboot\b|poweroff\b|shutdown\b|halt\b|reset\b|factory-reset\b|"
    r"delete\s+system\s+image\b|add\s+system\s+image\b|install\s+image\b|"
    r"rm\s+-rf\b|dd\s+if=|mkfs\b|wipefs\b|fdisk\b|parted\b|"
    r"reload\b|write\s+erase\b|erase\s+startup|format\b)",
    re.I,
)

# Sensitive VyOS config subtrees / management interfaces that trigger extra review ('protected: true').
_PROTECTED = re.compile(
    r"(^\s*(set|delete)\s+(system\s+login|service\s+ssh|service\s+https|vrf\s+name\s+mgmt|"
    r"interfaces\s+ethernet\s+eth0\b|system\s+ntp|pki\b)|"
    r"\beth0\b.*\bdelete\b|\bmgmt\b)",
    re.I | re.M,
)

# Plain VyOS operational `show ...` commands (optional `| match / count / no-more` filter, no shell chaining).
_SHOW_OK = re.compile(
    r"^\s*show\s+[\w\-\./:\s]+?(\s*\|\s*(match|exclude|count|no-more)\s+[^|;&`$<>]+)?\s*$",
    re.I,
)

# VyOS configuration lines permitted in approved changes (`set ...`, `delete ...`, `comment ...`).
_VYOS_CFG_LINE = re.compile(
    r"^\s*(set|delete|comment)\s+[a-z0-9][a-z0-9\-_./:@\"' ]+$",
    re.I,
)


class PolicyError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


def role_for_privilege(level):
    """Privilege mapping: 15 (vyattacfg/sudo) = approver, 1-14 (operator) = read-only, 0/None = refused."""
    if level is None or level < 1:
        return REFUSED
    return APPROVER if level >= 15 else READ_ONLY


def is_forbidden(command):
    return any(_FORBIDDEN.match(line.strip()) for line in str(command or "").splitlines())


def is_protected(text):
    return bool(_PROTECTED.search(str(text or "")))


def check_show(command):
    """Allow only plain VyOS `show` commands; never chained, sub-shelled, or redirected."""
    cmd = str(command or "").strip()
    if is_forbidden(cmd):
        raise PolicyError("forbidden", "This command is not permitted.")
    if not _SHOW_OK.match(cmd) or any(c in cmd for c in ";&`$><\n\r"):
        raise PolicyError("not_allowed", "Only read-only VyOS show commands are allowed.")
    return cmd


def check_vyos_config_cli(lines):
    """Validate VyOS `set` / `delete` / `comment` configuration lines."""
    out = []
    for raw in lines or []:
        line = str(raw).strip()
        if not line:
            continue
        if is_forbidden(line) or any(c in line for c in ";&`$><\n\r"):
            raise PolicyError("forbidden", f"Forbidden or unsafe characters in VyOS config line: {line[:80]}")
        if not _VYOS_CFG_LINE.match(line):
            raise PolicyError("not_allowed", f"VyOS config lines must start with set, delete, or comment: {line[:80]}")
        out.append(line)
    if not out:
        raise PolicyError("bad_request", "At least one VyOS set/delete command is required.")
    return out


def writes_allowed(mode, cr_hook=None):
    """Lab mode permits approved writes; production fails closed until a CR hook approves."""
    if mode == "lab":
        return True
    if mode == "production" and cr_hook is not None:
        return bool(cr_hook())
    return False


def require_write(role, mode, cr_hook=None):
    if role != APPROVER:
        raise PolicyError("privilege", "Your VyOS account privilege does not allow configuration changes.")
    if not writes_allowed(mode, cr_hook):
        raise PolicyError("mode", "Writes are disabled in this mode until a change request is approved.")


# ---- VyOS packet capture (bounded tcpdump / monitor traffic) ----
_CAPTURE_CLI = re.compile(
    r"^(?:tcpdump -i [A-Za-z0-9._-]+ -c \d{1,5} -w /tmp/nc-[0-9a-f]{8}\.pcap(?: [a-zA-Z0-9./: ]+)?|"
    r"monitor traffic interface [A-Za-z0-9._-]+ filter '[a-zA-Z0-9./: ]+' save /tmp/nc-[0-9a-f]{8}\.pcap)$"
)


def check_capture_cli(lines):
    for l in lines:
        s = str(l).strip()
        if not _CAPTURE_CLI.match(s) or is_forbidden(s) or any(c in s for c in ";&`$><\n\r"):
            raise PolicyError("forbidden", "Only bounded VyOS packet-capture commands are allowed.")
    return list(lines)


# ---- VyOS diagnostics (ping / traceroute) ----
_DIAG_TARGET = r"(?!-)[A-Za-z0-9.:-]{1,253}"
_DIAG_VRF = r"(?: vrf [A-Za-z0-9_-]{1,32})?"
_DIAG_CLI = re.compile(
    r"^(?:ping " + _DIAG_TARGET + r" count (?:[1-9]|1\d|20) size (?:3[6-9]|[4-9]\d|[1-9]\d\d|1[0-4]\d\d|1500)" + _DIAG_VRF
    + r"|traceroute " + _DIAG_TARGET + r" numeric max-ttl (?:[1-9]|[12]\d|30)" + _DIAG_VRF
    + r"|ping -c (?:[1-9]|1\d|20) -s (?:3[6-9]|[4-9]\d|[1-9]\d\d|1[0-4]\d\d|1500) -W [1-3] " + _DIAG_TARGET
    + r"|traceroute -n -w [1-3] -m (?:[1-9]|[12]\d|30) " + _DIAG_TARGET + r")$"
)


def check_diag(command):
    """Allow only bounded VyOS ping and traceroute commands; never chained, piped or interactive."""
    c = str(command or "").strip()
    if is_forbidden(c) or any(ch in c for ch in ";&`$>|<\n\r\t") or not _DIAG_CLI.match(c):
        raise PolicyError("not_allowed", "Only bounded ping and traceroute commands are allowed here.")
    return c


# Keep stub signatures for modules that import these names
def qos_show(command):
    return False


def check_tdr_cli(lines):
    raise PolicyError("not_supported", "TDR cable diagnostics are not supported on virtual VyOS interfaces.")


LATENCY_IF = "dum210"
LATENCY_CLI_ALLOWED = (
    f"set interfaces dummy {LATENCY_IF} description catclaw-latency-test",
    f"set interfaces dummy {LATENCY_IF} disable",
    f"delete interfaces dummy {LATENCY_IF} disable",
    f"delete interfaces dummy {LATENCY_IF}",
)


def check_latency_cli(lines):
    for l in lines:
        if str(l).strip() not in LATENCY_CLI_ALLOWED or is_forbidden(l):
            raise PolicyError("forbidden", f"Only fixed latency-test commands on {LATENCY_IF} are allowed.")
    return list(lines)
