#!/usr/bin/env bash
#
# ./setup.sh
#
#
#
chmod +x *.sh
set -euo pipefail

PORT="8765"

if [[ "${EUID}" -ne 0 ]]; then
  echo "Please run as root (e.g., sudo $0)" >&2
  exit 1
fi

add_rule_if_missing() {
  local cmd="$1"
  local proto="$2"

  if ! "${cmd}" -C INPUT -p "${proto}" --dport "${PORT}" -j ACCEPT 2>/dev/null; then
    "${cmd}" -A INPUT -p "${proto}" --dport "${PORT}" -j ACCEPT
    echo "Added ${cmd} rule for ${proto}/${PORT}"
  else
    echo "Rule already exists in ${cmd} for ${proto}/${PORT}"
  fi
}

# IPv4 rules
if command -v iptables >/dev/null 2>&1; then
  add_rule_if_missing "iptables" "tcp"
  add_rule_if_missing "iptables" "udp"
else
  echo "iptables not found; skipping IPv4 rules." >&2
fi

# IPv6 rules
if command -v ip6tables >/dev/null 2>&1; then
  add_rule_if_missing "ip6tables" "tcp"
  add_rule_if_missing "ip6tables" "udp"
else
  echo "ip6tables not found; skipping IPv6 rules." >&2
fi

# Persist rules across reboots
if command -v netfilter-persistent >/dev/null 2>&1; then
  netfilter-persistent save
  echo "Saved rules with netfilter-persistent."
elif [[ -d /etc/iptables ]]; then
  command -v iptables-save >/dev/null 2>&1 && iptables-save > /etc/iptables/rules.v4
  command -v ip6tables-save >/dev/null 2>&1 && ip6tables-save > /etc/iptables/rules.v6
  echo "Saved rules to /etc/iptables/rules.v4 and /etc/iptables/rules.v6."
else
  echo "Warning: No persistence tool found. Install 'iptables-persistent' (Debian/Ubuntu) or save rules with iptables-save/ip6tables-save." >&2
fi


pip install -r requirements.txt
